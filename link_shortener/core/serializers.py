from rest_framework import serializers

from .models import (
    Link, )

from .utils import generate_unique_shortcode


class LinkSerializer(serializers.ModelSerializer):
    short_code = serializers.SerializerMethodField(required=False)

    class Meta:
        model = Link
        fields = ('id', 'url', 'short_code', 'click_count',
                  'created_at', 'updated_at')
        read_only_fields = ('id', 'click_count', 'created_at',
                            'updated_at')

    def get_short_code(self, obj):
        return obj.short_code

    def create(self, validated_data):
        validated_data['short_code'] = generate_unique_shortcode()
        return super().create(validated_data)
