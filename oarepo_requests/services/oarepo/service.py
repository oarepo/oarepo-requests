# SPDX-FileCopyrightText: 2024 CESNET z.s.p.o
# SPDX-License-Identifier: MIT

"""OARepo extension to invenio-requests service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from invenio_drafts_resources.records.api import Record
from invenio_records_resources.services import LinksTemplate, ServiceSchemaWrapper
from invenio_records_resources.services.base.links import EndpointLink
from invenio_records_resources.services.uow import IndexRefreshOp, unit_of_work
from invenio_requests import current_request_type_registry
from invenio_requests.services import RequestsService
from oarepo_workflows.requests import RequestTypeWithCreationChecks

from oarepo_requests.errors import UnknownRequestTypeError
from oarepo_requests.proxies import current_oarepo_requests
from oarepo_requests.services.results import (
    RequestTypesList,
    StringEntityResolverExpandableField,
)
from oarepo_requests.types import DefaultReceiverMixin
from oarepo_requests.types.generic import TopicConvertingRequestType
from oarepo_requests.utils import (
    allowed_request_types_for_record,
    resolve_reference_dict,
)

if TYPE_CHECKING:
    from datetime import datetime

    from flask_principal import Identity
    from invenio_db.uow import UnitOfWork
    from invenio_requests.customizations import RequestType
    from invenio_requests.services.requests.results import RequestItem
    from invenio_requests.services.results import (
        EntityResolverExpandableField,
        MultiEntityResolverExpandableField,
    )


def drop_undeclared_user_access_request_payload(request_type: RequestType, data: dict[str, Any]) -> dict[str, Any]:
    """Drop the payload fields a user access request does not declare.

    WORKAROUND, remove once fixed in upstream invenio-rdm-records: its
    ``AccessService.create_user_access_request`` puts everything ``RequestAccessSchema``
    loads into the payload, including the guest-only fields of the access request form
    (``email``, ``full_name``, ``consent_to_share_personal_data``), while
    ``UserAccessRequest.payload_schema`` declares only ``permission`` and ``message``.
    Upstream ``RequestsService.create`` loads with ``raise_errors=False`` and drops them
    silently; the strict load in ``OARepoRequestsService.create`` would reject every
    access request of a logged-in user with "Unknown field".
    """
    if request_type.type_id != "user-access-request" or not request_type.payload_schema:
        return data
    payload = data.get("payload") or {}
    return {
        **data,
        "payload": {k: v for k, v in payload.items() if k in request_type.payload_schema},
    }


class OARepoRequestsService(RequestsService):
    """OARepo extension to invenio-requests service."""

    @property
    def expandable_fields(
        self,
    ) -> list[EntityResolverExpandableField | MultiEntityResolverExpandableField]:
        """Get expandable fields."""
        return [
            *super().expandable_fields,
            StringEntityResolverExpandableField("payload.created_topic"),
        ]

    @property
    def request_type_schema(self) -> ServiceSchemaWrapper:
        """Request type schema."""
        return ServiceSchemaWrapper(self, self.config.request_type_schema)

    @unit_of_work()
    @override
    def create(
        self,
        identity: Identity,
        data: dict[str, Any] | None,
        request_type: str | RequestType,
        receiver: dict[str, str] | Any | None = None,
        creator: dict[str, str] | Any | None = None,
        topic: Any | None = None,
        *args: Any,
        expires_at: datetime | None = None,
        uow: UnitOfWork,
        expand: bool = False,
        **kwargs: Any,
    ) -> RequestItem:
        """Create a request.

        :param identity: Identity of the user creating the request.
        :param data: Data of the request.
        :param request_type: Type of the request.
        :param receiver: Receiver of the request. If unfilled, a default receiver from workflow is used.
        :param creator: Creator of the request.
        :param topic: Topic of the request.
        :param expires_at: Expiration date of the request.
        :param uow: Unit of work.
        :param expand: Expand the response.
        :param args: Additional arguments.
        :param kwargs: Additional keyword arguments.
        """
        # TODO: invenio suggest None topic can be here but we do not expect it
        if topic is None:
            raise ValueError("")
        if isinstance(request_type, str):
            try:
                request_type = current_request_type_registry.lookup(request_type)
            except KeyError as exc:
                raise UnknownRequestTypeError(request_type) from exc
        data = data or {}
        if "payload" not in data and request_type.payload_schema:
            data["payload"] = {}
        data = drop_undeclared_user_access_request_payload(request_type, data)
        schema = self._wrap_schema(request_type.marshmallow_schema())
        data, _ = schema.load(
            data,
            context={"identity": identity},
            raise_errors=True,
        )
        # ask to convert the topic. For example, for publish_metadata, the topic here is the previously published record
        # but we need the draft that we are publishing.
        if isinstance(request_type, TopicConvertingRequestType):
            topic = request_type.convert_topic(identity, topic)

        if receiver is None:
            if isinstance(request_type, DefaultReceiverMixin):
                receiver = request_type.default_request_receiver(identity, topic, creator or identity, data)
            else:
                # if explicit creator is not passed, use current identity - this is in sync with invenio_requests
                receiver = current_oarepo_requests.default_request_receiver(
                    identity, request_type, topic, creator or identity, data
                )

        if isinstance(request_type, RequestTypeWithCreationChecks):
            # raise exception if can't
            request_type.can_create(identity, data, receiver, topic, creator)

        result = super().create(
            identity=identity,
            data=data,
            request_type=request_type,
            receiver=receiver,
            creator=creator,
            topic=topic,
            expires_at=expires_at,
            expand=expand,
            uow=uow,
        )
        uow.register(IndexRefreshOp(indexer=self.indexer, index=self.record_cls.index))  # ty:ignore[missing-attribute]
        return result

    def applicable_request_types(self, identity: Identity, topic: Record | dict[str, str]) -> RequestTypesList:
        """Get applicable request types for a record."""
        topic = resolve_reference_dict(topic) if not isinstance(topic, Record) else topic
        if not isinstance(topic, Record):
            raise TypeError("Trying to find applicable request types on non-record entity")

        allowed_request_types = allowed_request_types_for_record(identity, topic)
        return RequestTypesList(
            service=self,
            identity=identity,
            results=list(allowed_request_types.values()),
            links_tpl=LinksTemplate({"self": EndpointLink("requests.applicable_request_types")}),
            record=topic,
        )
