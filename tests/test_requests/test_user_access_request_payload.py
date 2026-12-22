# SPDX-FileCopyrightText: 2026 CESNET z.s.p.o
# SPDX-License-Identifier: MIT

from __future__ import annotations

from invenio_rdm_records.requests.access import UserAccessRequest

from oarepo_requests.services.oarepo.service import (
    drop_undeclared_user_access_request_payload,
)
from oarepo_requests.types import PublishDraftRequestType


def test_user_access_request_drops_guest_fields():
    # what invenio-rdm-records' create_user_access_request passes (workaround, see the helper)
    data = {
        "payload": {
            "permission": "view",
            "message": "may I?",
            "email": "user@example.org",
            "full_name": "A User",
            "consent_to_share_personal_data": "true",
        }
    }
    assert drop_undeclared_user_access_request_payload(UserAccessRequest, data) == {
        "payload": {"permission": "view", "message": "may I?"}
    }


def test_other_request_types_keep_their_payload():
    data = {"payload": {"version": "v1", "unknown": "x"}}
    assert drop_undeclared_user_access_request_payload(PublishDraftRequestType, data) is data
