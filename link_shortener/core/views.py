from asgiref.sync import sync_to_async

from django.db import DatabaseError, connection
from django.http import (
    Http404, HttpResponse, HttpResponseGone, HttpResponseRedirect, )
from django.utils import timezone

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from .caching import (
    GONE, cached_state, forget_short_code, remember_gone, remember_redirect, )

from .counting import record_click

from .disk import (
    DiskFullError, ensure_capacity, )

from .models import (
    Link, )

from .serializers import (
    LinkSerializer, )


class InsufficientStorage(APIException):
    status_code = status.HTTP_507_INSUFFICIENT_STORAGE
    default_detail = 'Insufficient storage: the data volume is full.'


def _database_answers():
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
        cursor.fetchone()


async def health(request):
    """200 while the process is up and PostgreSQL answers, 503 otherwise."""
    try:
        await sync_to_async(_database_answers, thread_sensitive=True)()
    except DatabaseError:
        return HttpResponse(status=503)
    return HttpResponse(status=200)


async def redirect_link(request, short_code):
    state = await cached_state(short_code)

    if state is None:
        try:
            link = await Link.objects.only('url', 'deleted_at').aget(
                short_code=short_code)
        except Link.DoesNotExist:
            raise Http404

        if link.deleted_at is not None:
            await remember_gone(short_code)
            return HttpResponseGone()

        await remember_redirect(short_code, link.url)
        destination = link.url
    elif state[0] == GONE:
        return HttpResponseGone()
    else:
        destination = state[1]

    record_click(short_code)

    response = HttpResponseRedirect(destination)
    response['Cache-Control'] = 'private, no-store'
    return response


class LinkViewSet(viewsets.ModelViewSet):
    queryset = Link.objects.all()
    serializer_class = LinkSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    lookup_field = 'short_code'

    def get_queryset(self):
        if self.request.user.is_anonymous:
            return Link.objects.none()

        if self.request.user.is_staff:
            queryset = super().get_queryset()
        else:
            queryset = Link.objects.filter(owner=self.request.user)

        if self.action == 'list':
            queryset = queryset.filter(deleted_at__isnull=True)

        return queryset

    def perform_create(self, serializer):
        try:
            ensure_capacity()
        except DiskFullError:
            raise InsufficientStorage()
        serializer.save(owner=self.request.user)

    def perform_update(self, serializer):
        instance = serializer.save()
        forget_short_code(instance.short_code)

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=['deleted_at', 'updated_at'])
        forget_short_code(instance.short_code)

    @action(detail=True,
            methods=['get'],
            url_path='details',
            permission_classes=[permissions.IsAuthenticated])
    def details(self, request, short_code=None):
        instance = self.get_object()
        if instance.owner != request.user:
            return Response({'detail': 'Not authorized'},
                            status=status.HTTP_401_UNAUTHORIZED)

        serializer = self.get_serializer(instance)
        return Response(serializer.data, status=status.HTTP_200_OK)
