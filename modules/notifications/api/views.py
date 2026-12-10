"""Notification APIs: own list, mark read, mark all read."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import success_response
from modules.notifications.models import Notification
from modules.notifications.serializers import NotificationSerializer


class NotificationListAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = None

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        if request.query_params.get("unread") == "true":
            qs = qs.filter(is_read=False)
        return EnvelopePagination().paginate_list(qs, NotificationSerializer, request, view=self)


class NotificationMarkReadAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = None

    def post(self, request, pk):
        note = get_object_or_404(Notification, pk=pk, user=request.user)
        if not note.is_read:
            note.is_read = True
            note.read_at = timezone.now()
            note.save(update_fields=["is_read", "read_at", "updated_at"])
        return success_response("Notification marked read.", NotificationSerializer(note).data)


class NotificationMarkAllReadAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = None

    def post(self, request):
        updated = Notification.objects.filter(user=request.user, is_read=False).update(
            is_read=True, read_at=timezone.now(), updated_at=timezone.now())
        return success_response("All notifications marked read.", {"updated": updated})
