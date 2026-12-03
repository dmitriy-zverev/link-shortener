from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class Link(models.Model):

    url = models.TextField(blank=False,
                           null=False)
    short_code = models.CharField(unique=True,
                                  max_length=11,
                                  blank=False,
                                  null=False)
    owner = models.ForeignKey(User,
                              on_delete=models.CASCADE,
                              null=True,
                              blank=True,
                              db_index=False,
                              related_name='link')
    click_count = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        owner = self.owner.username if self.owner else 'no owner'
        return f'{self.short_code} ({owner}) -> {self.url}'
