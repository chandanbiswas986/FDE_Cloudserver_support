from __future__ import annotations

from typing import Any
from uuid import uuid4

from .models import NormalizedTicket
from .utils import normalize_whitespace, utc_now_iso

VALID_CHANNELS = {'email', 'chat', 'docs_comment', 'forum'}
VALID_TIERS = {'enterprise', 'business', 'standard'}
VALID_REGIONS = {'north_america', 'europe', 'asia_pacific', 'latin_america'}
VALID_FLUENCY = {'fluent', 'non_fluent'}


class TicketIngester:
    def normalize(self, payload: Any) -> NormalizedTicket:
        if not isinstance(payload, dict):
            payload = {
                'ticket_id': f'MALFORMED-{uuid4().hex[:8]}',
                'channel': 'unknown',
                'subject': 'Malformed ticket payload',
                'body': normalize_whitespace(payload),
            }

        channel = normalize_whitespace(payload.get('channel', '')).lower() or 'unknown'
        if channel not in VALID_CHANNELS:
            channel = 'unknown'

        subject = normalize_whitespace(payload.get('subject', ''))
        body = normalize_whitespace(payload.get('body', ''))
        if not subject and channel == 'chat':
            subject = 'Live chat request'
        elif not subject and channel == 'docs_comment':
            subject = 'Documentation comment'
        elif not subject and channel == 'forum':
            subject = 'Community forum post'
        elif not subject and channel == 'email':
            subject = 'Email support request'
        elif not subject:
            subject = 'Support request'

        if not body:
            body = '[empty ticket body]'

        customer_tier = normalize_whitespace(payload.get('customer_tier', 'standard')).lower()
        if customer_tier not in VALID_TIERS:
            customer_tier = 'standard'

        customer_region = normalize_whitespace(payload.get('customer_region', 'north_america')).lower()
        if customer_region not in VALID_REGIONS:
            customer_region = 'north_america'

        language_fluency = normalize_whitespace(payload.get('language_fluency', 'fluent')).lower()
        if language_fluency not in VALID_FLUENCY:
            language_fluency = 'fluent'

        return NormalizedTicket(
            ticket_id=normalize_whitespace(payload.get('ticket_id', '')) or f'TKT-{uuid4().hex[:8]}',
            channel=channel,
            subject=subject,
            body=body,
            received_at=normalize_whitespace(payload.get('received_at', '')) or utc_now_iso(),
            customer_id=normalize_whitespace(payload.get('customer_id', '')) or 'UNKNOWN-CUSTOMER',
            customer_name=normalize_whitespace(payload.get('customer_name', '')) or 'Customer',
            customer_tier=customer_tier,
            customer_region=customer_region,
            language_fluency=language_fluency,
            original_payload=payload,
            labels=payload.get('labels') or {},
        )
