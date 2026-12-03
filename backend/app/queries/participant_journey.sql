SELECT DISTINCT
    global_participant_id,
    global_contact_id,
    global_event_id,
    program_id,
    course_event_name,
    course_type,
    course_event_start_date,
    registration_date,
    participant_status,
    transaction_status,
    event_language,
    apex_name,
    event_state,
    event_district,
    desk_id
FROM v_llm_participant_registrations
WHERE (LOWER(global_contact_id) = LOWER(:ident) OR LOWER(participant_email) = LOWER(:ident))
  {{DESK_FILTER}}
ORDER BY course_event_start_date ASC NULLS LAST, registration_date ASC
