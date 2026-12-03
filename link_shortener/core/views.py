from django.http import Http404, HttpResponseGone, HttpResponseRedirect
from django.utils import timezone

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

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


async def redirect_link(request, short_code):
    try:
        link = await Link.objects.only('url', 'deleted_at').aget(
            short_code=short_code)
    except Link.DoesNotExist:
        raise Http404

    if link.deleted_at is not None:
        return HttpResponseGone()

    record_click(short_code)

    response = HttpResponseRedirect(link.url)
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

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=['deleted_at', 'updated_at'])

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
