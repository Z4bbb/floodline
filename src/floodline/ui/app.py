"""The dashboard. Run from the repo root: streamlit run src/floodline/ui/app.py

Report text, and anything a model or a user wrote, is shown only with st.text. It
never goes into markdown, a label, a heading or the map.

Buttons act in on_click callbacks, so a click from a page that is out of date still
gets an answer, such as "already decided".
"""

import streamlit as st

from floodline.matching import Barangay, load_barangays, load_centres
from floodline.schemas import Action, Urgency
from floodline.storage import Record
from floodline.ui import actions, view
from floodline.ui.mapview import map_html

_LOCAL_ADDRESSES = ("localhost", "127.0.0.1")
_CLEAR_LINK = "clear"
_MAX_REPORT_LENGTH = 2000
_TEXT_KEY = "paste"


def _ui() -> dict:
    """What is kept between runs.

    Get the dict before slow work and change it directly: writing to
    st.session_state can stop the run for a newer click before the write is made.
    """
    return st.session_state.setdefault("ui", {})


def _show_flash() -> None:
    outcome = _ui().pop("flash", None)
    if outcome is None:
        return
    show = {"success": st.success, "warning": st.warning, "error": st.error}
    show[outcome.level](outcome.message)
    if outcome.detail:
        st.text(f"Details: {outcome.detail}")


def _edit_keys(report_id: str) -> tuple[str, str, str]:
    return f"urgency_{report_id}", f"barangay_{report_id}", f"duplicate_{report_id}"


def _on_approve(report_id: str) -> None:
    ui = _ui()
    if any(st.session_state.get(k) is not None for k in _edit_keys(report_id)):
        ui["flash"] = actions.Outcome(
            "warning",
            f"{report_id} was NOT approved, because edit fields are set. "
            "Save the edit, or clear the edit fields and approve.",
        )
        return
    ui["flash"] = actions.decide_report(report_id, Action.APPROVE)


def _on_clear_edit(report_id: str) -> None:
    for key in _edit_keys(report_id):
        st.session_state[key] = None


def _on_edit(report_id: str) -> None:
    ui = _ui()
    urgency, code, link = (st.session_state.get(k) for k in _edit_keys(report_id))
    ui["flash"] = actions.decide_report(
        report_id,
        Action.EDIT,
        urgency=urgency,
        barangay_code=code,
        duplicate_of=None if link == _CLEAR_LINK else link,
        clear_duplicate=link == _CLEAR_LINK,
    )


def _on_reject(report_id: str) -> None:
    ui = _ui()
    reason = st.session_state.get(f"reason_{report_id}")
    ui["flash"] = actions.decide_report(report_id, Action.REJECT, reason=reason)


def _on_retry(report_id: str) -> None:
    ui = _ui()
    with st.spinner("Processing"):
        ui["flash"] = actions.retry_report(report_id)


def _on_submit(anyway: bool) -> None:
    ui = _ui()
    text = st.session_state.get(_TEXT_KEY, "")
    offered = ui.pop("repeat", None)
    last_text, last_id = ui.get("last_stored", (None, None))
    if text == last_text and not (anyway and offered):
        # Nothing is dropped: the text stays in the box and can still be sent
        ui["repeat"] = last_id
        return
    with st.spinner("Processing"):
        outcome = actions.submit_report(text)
        if outcome.saved:
            ui["last_stored"] = (text, outcome.report_id)
        ui["flash"] = outcome
    if outcome.saved:
        st.session_state[_TEXT_KEY] = ""


def _place_name(code: str | None, barangays: dict[str, Barangay]) -> str:
    if code is None:
        return "not confirmed"
    barangay = barangays.get(code)
    if barangay is None:
        return f"{code} (not in the barangay list)"
    return f"{barangay.name}, {barangay.city}"


def _lines(*lines: str) -> None:
    st.text("\n".join(lines))


def _details(
    record: Record, by_id: dict[str, Record], barangays: dict[str, Barangay]
) -> None:
    now = view.effective(record)
    rejected = view.rejected_ids(by_id.values())

    st.markdown("**Report text**")
    st.text(record.report.text)
    st.text(f"Received: {record.report.received_at.isoformat(' ', 'minutes')}")

    st.markdown("**Priority**")
    original = view.original_urgency(record)
    if now.urgency_edited:
        _lines(
            f"Urgency: {view.urgency_word(now.urgency)} (set by coordinator)",
            f"Original from the rules: {view.urgency_word(original)}",
        )
    else:
        st.text(f"Urgency: {view.urgency_word(now.urgency)}")
    if record.priority is not None:
        _lines("Reasons:", *(f"- {reason}" for reason in record.priority.reasons))

    st.markdown("**Intake**")
    intake = record.intake_result
    if intake is None:
        st.text(
            "Not processed. Processing did not finish, so there are no results, "
            "attempt count or failure reason."
        )
    else:
        _lines(
            f"Status: {intake.status.value.replace('_', ' ')}",
            f"Model attempts: {intake.attempts}",
        )
        if intake.reason:
            st.text(f"Failure reason: {intake.reason}")
        fields = intake.fields
        if fields is not None:
            vulnerable = ", ".join(v.value for v in fields.vulnerable)
            _lines(
                "Extracted by the model (check against the report):",
                f"- Place words: {fields.place_text or 'none'}",
                f"- People: {fields.people or 'not stated'}",
                f"- Vulnerable: {vulnerable or 'none mentioned'}",
                f"- Hazard: {fields.hazard.value}",
                f"- Need: {fields.need.value}",
            )

    st.markdown("**Place**")
    location = record.location_result
    if location is None:
        st.text("Match status: not checked")
    else:
        st.text(f"Match status: {location.status.value}")
        if location.candidates:
            _lines(
                "Candidates:",
                *(f"- {b.name}, {b.city}" for b in location.candidates),
            )
    if now.barangay_edited:
        _lines(
            f"Barangay: {_place_name(now.barangay_code, barangays)} "
            "(set by coordinator)",
            "Original: "
            + _place_name(view.original_barangay_code(record), barangays),
        )
    elif now.barangay_code is None:
        st.warning("Place not confirmed.")
    else:
        st.text(f"Barangay: {_place_name(now.barangay_code, barangays)}")

    st.markdown("**Duplicate check**")
    duplicate = record.duplicate_result
    if duplicate is None:
        st.text("Not checked")
    else:
        found = duplicate.duplicate_of
        _lines(
            f"Model or rule result: {found or 'no duplicate found'}"
            + view.rejected_note(found, rejected),
            f"Check complete: {'yes' if duplicate.checked else 'no'}",
        )
        if duplicate.reason:
            st.text(f"Why incomplete: {duplicate.reason}")
        if duplicate.unchecked:
            st.text(f"Not compared: {', '.join(duplicate.unchecked)}")
    if now.duplicate_edited:
        st.text(
            f"Coordinator: duplicate of {now.duplicate_of}"
            + view.rejected_note(now.duplicate_of, rejected)
            if now.duplicate_of
            else "Coordinator: duplicate link cleared"
        )
    if now.duplicate_of is not None:
        linked = by_id.get(now.duplicate_of)
        word = "Duplicate" if now.duplicate_edited else "Possible duplicate"
        st.warning(
            f"{word} of {now.duplicate_of}"
            f"{view.rejected_note(now.duplicate_of, rejected)}. "
            "Nothing is merged or removed."
        )
        if linked is not None:
            st.text(f"Text of {now.duplicate_of}:")
            st.text(linked.report.text)

    st.markdown("**Decision**")
    decision = record.decision
    if decision is None:
        st.text("Waiting for your decision")
        return
    _lines(
        f"Action: {decision.action.value}",
        f"Decided: {decision.decided_at.isoformat(' ', 'minutes')}",
    )
    if decision.reason:
        st.text(f"Reason: {decision.reason}")


def _controls(
    record: Record, by_id: dict[str, Record], barangays: dict[str, Barangay]
) -> None:
    """Approve, edit and reject. Every key has the report id, so nothing carries over."""
    report_id = record.report.id
    urgency_key, barangay_key, duplicate_key = _edit_keys(report_id)
    st.markdown("**Your decision**")
    if record.priority is None:
        st.text(
            "This report has no urgency, so it cannot be approved. "
            "Edit it and set an urgency, or reject it."
        )
    else:
        st.button(
            f"Approve {report_id}",
            key=f"approve_{report_id}",
            on_click=_on_approve,
            args=(report_id,),
        )

    # Not in a form: Approve has to see what is selected here
    st.selectbox(
        f"New urgency for {report_id}",
        list(Urgency),
        index=None,
        format_func=view.urgency_word,
        placeholder="No change",
        key=urgency_key,
    )
    st.selectbox(
        f"New barangay for {report_id}",
        sorted(barangays, key=lambda c: (barangays[c].name, barangays[c].city, c)),
        index=None,
        format_func=lambda c: _place_name(c, barangays),
        placeholder="No change",
        key=barangay_key,
    )
    st.selectbox(
        f"Duplicate link for {report_id}",
        [_CLEAR_LINK, *(other for other in sorted(by_id) if other != report_id)],
        index=None,
        format_func=lambda v: (
            "Clear the duplicate link" if v == _CLEAR_LINK else f"Duplicate of {v}"
        ),
        placeholder="No change",
        key=duplicate_key,
    )
    st.button(
        f"Save edit of {report_id}",
        key=f"save_{report_id}",
        on_click=_on_edit,
        args=(report_id,),
    )
    st.button(
        f"Clear edit fields of {report_id}",
        key=f"clear_{report_id}",
        on_click=_on_clear_edit,
        args=(report_id,),
    )

    with st.form(f"reject_{report_id}", enter_to_submit=False):
        st.text_input(
            f"Reason for rejecting {report_id} (required)",
            max_chars=500,
            key=f"reason_{report_id}",
        )
        st.form_submit_button(
            f"Reject {report_id}",
            key=f"rejectbtn_{report_id}",
            on_click=_on_reject,
            args=(report_id,),
        )


def _queue_tab(
    records: list[Record],
    by_id: dict[str, Record],
    barangays: dict[str, Barangay],
) -> None:
    waiting = view.queue(records)
    if not waiting:
        st.info("No reports are waiting for a decision.")
        return
    rejected = view.rejected_ids(records)
    unprocessed = [r.report.id for r in waiting if view.is_unprocessed(r)]
    manual = [r.report.id for r in waiting if view.is_manual_review(r)]
    if unprocessed:
        st.error(f"NOT PROCESSED, needs attention: {', '.join(unprocessed)}")
    if manual:
        st.warning(f"MANUAL REVIEW, needs attention: {', '.join(manual)}")
    st.text(
        f"{len(waiting)} waiting. Reports without an urgency come first, then "
        "critical, high, medium and low, oldest first."
    )
    for record in waiting:
        report_id = record.report.id
        stuck = view.is_unprocessed(record)
        with st.expander(
            view.card_label(record, rejected),
            expanded=stuck,
            key=f"card_{report_id}",
        ):
            if stuck:
                st.text(
                    "A report still being processed in another tab also shows as "
                    "not processed. Wait a minute before you retry."
                )
                st.button(
                    f"Retry {report_id}",
                    key=f"retry_{report_id}",
                    on_click=_on_retry,
                    args=(report_id,),
                )
            _details(record, by_id, barangays)
            _controls(record, by_id, barangays)


def _decided_tab(
    records: list[Record],
    by_id: dict[str, Record],
    barangays: dict[str, Barangay],
) -> None:
    done = view.decided(records)
    if not done:
        st.info("No decisions yet.")
    rejected = view.rejected_ids(records)
    for record in done:
        with st.expander(
            view.card_label(record, rejected), key=f"done_{record.report.id}"
        ):
            _details(record, by_id, barangays)


def _map_tab(records: list[Record], barangays: dict[str, Barangay]) -> None:
    st.info(
        "Each marker is the centre of a barangay, not the exact position of a "
        "report. Rejected reports are not shown."
    )
    try:
        points, unplaced = view.map_data(records, barangays, load_centres())
    except Exception as error:
        st.error("The map could not be built. The other tabs still work.")
        st.text(f"Details: {type(error).__name__}")
        return
    rejected = view.rejected_ids(records)
    left, right = st.columns([3, 1])
    with left:
        if points:
            try:
                st.iframe(
                    map_html(points),
                    height=520,
                    alt="Map of report counts and highest urgency by barangay. "
                    "The same information is listed below the map.",
                )
            except Exception as error:
                st.error("The map could not be drawn. The list below still applies.")
                st.text(f"Details: {type(error).__name__}")
            _lines(*(view.point_summary(point) for point in points))
        else:
            st.text("No report has a confirmed place.")
    with right:
        st.markdown("**Not on the map**")
        if not unplaced:
            st.text("None")
        for record in unplaced:
            st.text(view.card_label(record, rejected))


def _new_report_tab() -> None:
    st.warning("Fictional data only. Do not enter real names, numbers or addresses.")
    st.text("Submitting sends the text to DeepSeek.")
    with st.form("new_report", enter_to_submit=False):
        st.text_area(
            "Report text (fictional data only)",
            max_chars=_MAX_REPORT_LENGTH,
            key=_TEXT_KEY,
        )
        repeat = _ui().get("repeat")
        if repeat is not None:
            st.warning(
                f"This same text was just submitted as {repeat}. It has NOT been "
                "sent again. If it is a second report, choose Submit anyway."
            )
        st.form_submit_button(
            "Submit report", key="submit_report", on_click=_on_submit, args=(False,)
        )
        if repeat is not None:
            st.form_submit_button(
                "Submit anyway",
                key="submit_anyway",
                on_click=_on_submit,
                args=(True,),
            )


def main() -> None:
    st.set_page_config(page_title="Floodline (prototype)", layout="wide")
    st.title("Floodline")
    st.error(
        "PROTOTYPE with fictional data. Not for live emergencies. "
        "In a real emergency, call the local emergency services."
    )
    if st.get_option("server.address") not in _LOCAL_ADDRESSES:
        st.error(
            "The dashboard has no sign-in, so it only runs on this computer. Start "
            "it from the repo root, or with --server.address localhost."
        )
        st.stop()
    # Always present, so a message does not move the tabs and reset the open one
    with st.container():
        _show_flash()

    try:
        records = actions.load_records()
        barangays = {b.code: b for _, b in load_barangays()}
    except Exception as error:
        st.error("The reports could not be loaded.")
        st.text(f"Details: {type(error).__name__}")
        return
    by_id = {record.report.id: record for record in records}

    queue_tab, decided_tab, map_tab, new_tab = st.tabs(
        ["Queue", "Decided", "Map", "New report"]
    )
    with queue_tab:
        _queue_tab(records, by_id, barangays)
    with decided_tab:
        _decided_tab(records, by_id, barangays)
    with map_tab:
        _map_tab(records, barangays)
    with new_tab:
        _new_report_tab()


main()
