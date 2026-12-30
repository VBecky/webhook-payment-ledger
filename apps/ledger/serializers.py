from rest_framework import serializers

from .models import Account, JournalEntry, LedgerLine


class AccountSerializer(serializers.ModelSerializer):
    balance = serializers.DecimalField(source="cached_balance", max_digits=19,
                                       decimal_places=2, read_only=True)

    class Meta:
        model = Account
        fields = ["id", "code", "name", "type", "currency", "balance",
                  "allow_negative", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "balance", "created_at", "updated_at"]

    def validate_currency(self, value):
        value = value.upper()
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError("Currency must be a 3-letter code.")
        return value

    def validate_code(self, value):
        return value.strip().upper()

    def validate(self, attrs):
        if self.instance is not None:
            # Type/currency/code define what cached_balance means; changing
            # them after creation would silently corrupt balance semantics.
            for field in ("type", "currency", "code"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError(
                        {field: f"Account {field} cannot be changed after creation."})
            if attrs.get("allow_negative") is False \
                    and self.instance.cached_balance < 0:
                raise serializers.ValidationError(
                    {"allow_negative": "Balance is negative; cannot disallow negatives."})
        return attrs


class LedgerLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source="account.code", read_only=True)

    class Meta:
        model = LedgerLine
        fields = ["id", "entry", "account", "account_code", "direction",
                  "amount", "currency", "created_at"]
        read_only_fields = fields


class JournalEntrySerializer(serializers.ModelSerializer):
    lines = LedgerLineSerializer(many=True, read_only=True)
    is_reversed = serializers.BooleanField(read_only=True)

    class Meta:
        model = JournalEntry
        fields = ["id", "reference", "description", "currency", "source_type",
                  "reversal_of", "is_reversed", "webhook_event_id",
                  "posted_at", "created_at", "lines"]
        read_only_fields = fields


class ManualLineSerializer(serializers.Serializer):
    account = serializers.IntegerField()
    direction = serializers.ChoiceField(choices=LedgerLine.Direction.values)
    amount = serializers.CharField()  # string money; floats never accepted


class ManualEntrySerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=128)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True)
    lines = ManualLineSerializer(many=True)


class ReverseEntrySerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=128)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True)
