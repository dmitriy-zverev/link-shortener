from django.http import Http404, HttpResponseRedirect

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .counting import record_click

from .models import (
    Link, )

from .serializers import (
    LinkSerializer, )


async def redirect_link(request, short_code):
    try:
        url = await Link.objects.values_list('url', flat=True).aget(
            short_code=short_code)
    except Link.DoesNotExist:
        raise Http404

    record_click(short_code)

    response = HttpResponseRedirect(url)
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
            return super().get_queryset()

        return Link.objects.filter(author=self.request.user)

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    @action(detail=True,
            methods=['get'],
            url_path='details',
            permission_classes=[permissions.IsAuthenticated])
    def details(self, request, short_code=None):
        instance = self.get_object()
        if instance.author != request.user:
            return Response({'detail': 'Not authorized'},
                            status=status.HTTP_401_UNAUTHORIZED)

        serializer = self.get_serializer(instance)
        return Response(serializer.data, status=status.HTTP_200_OK)
