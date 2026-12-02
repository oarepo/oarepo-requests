# SPDX-FileCopyrightText: 2024 CESNET z.s.p.o
# SPDX-License-Identifier: MIT

from __future__ import annotations


def test_delete(
    requests_model,
    logged_client,
    record_factory,
    users,
    urls,
    submit_request_on_record,
    link2testclient,
    search_clear,
):
    creator = users[0]
    receiver = users[1]
    creator_client = logged_client(creator)
    receiver_client = logged_client(receiver)

    record1 = record_factory(creator.identity)
    record2 = record_factory(creator.identity)
    record3 = record_factory(creator.identity)
    record1_id = record1["id"]
    record2_id = record2["id"]
    record3_id = record3["id"]
    requests_model.Record.index.refresh()
    requests_model.Draft.index.refresh()
    lst = creator_client.get(urls["BASE_URL"])
    assert len(lst.json["hits"]["hits"]) == 3

    resp_request_submit = submit_request_on_record(
        creator.identity,
        record1_id,
        "delete_published_record",
        create_additional_data={"payload": {"removal_reason": "test reason"}},
    )

    record = receiver_client.get(f"{urls['BASE_URL']}/{record1_id}?expand=true")
    assert record.json["expanded"]["requests"][0]["links"]["actions"].keys() == {
        "accept",
        "decline",
    }
    receiver_client.post(
        link2testclient(record.json["expanded"]["requests"][0]["links"]["actions"]["accept"]),
    )

    requests_model.Record.index.refresh()
    requests_model.Draft.index.refresh()
    lst = creator_client.get(urls["BASE_URL"])
    assert len(lst.json["hits"]["hits"]) == 2

    deleted_record_api_response = creator_client.get(f"{urls['BASE_URL']}/{record1_id}")
    assert deleted_record_api_response.status_code == 410

    resp_request_submit = submit_request_on_record(
        creator.identity,
        record2_id,
        "delete_published_record",
        create_additional_data={"payload": {"removal_reason": "test reason"}},
    )
    record = receiver_client.get(f"{urls['BASE_URL']}/{record2_id}?expand=true")
    receiver_client.post(link2testclient(record.json["expanded"]["requests"][0]["links"]["actions"]["decline"]))
    declined_request = creator_client.get(f"{urls['BASE_URL_REQUESTS']}/{resp_request_submit['id']}")
    assert declined_request.json["status"] == "declined"

    resp_request_submit = submit_request_on_record(
        creator.identity,
        record3_id,
        "delete_published_record",
        create_additional_data={"payload": {"removal_reason": "test reason"}},
    )
    record = creator_client.get(f"{urls['BASE_URL']}/{record3_id}?expand=true")
    assert record.json["expanded"]["requests"][0]["links"]["actions"].keys() == {"cancel"}
    creator_client.post(
        link2testclient(record.json["expanded"]["requests"][0]["links"]["actions"]["cancel"]),
    )
    canceled_request = creator_client.get(f"{urls['BASE_URL_REQUESTS']}/{resp_request_submit['id']}")
    assert canceled_request.json["status"] == "cancelled"


def test_submitted_delete_request_description_depends_on_viewer(
    record_factory,
    users,
    submit_request_on_record,
):
    creator, receiver, other = users[0], users[1], users[2]
    record = record_factory(creator.identity)
    request = submit_request_on_record(
        creator.identity,
        record["id"],
        "delete_published_record",
        create_additional_data={"payload": {"removal_reason": "test reason"}},
    )._request
    topic = request.topic.resolve()

    def description(user):
        return request.type.stateful_description(user.identity, topic=topic, request=request)

    assert description(creator) == (
        "Permission to delete record requested. You will be notified about the decision by email."
    )
    assert description(receiver) == (
        "You have been asked to approve the request to permanently delete the record. "
        "You can approve or reject the request."
    )
    assert description(other) == "Permission to delete record (including files) requested. "
