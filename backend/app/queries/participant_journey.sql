SELECT DISTINCT
    global_participant_id,
    global_contact_id,
    participant_name,
    participant_email,
    participant_age,
    participant_gender,
    participant_district,
    participant_state,
    participant_occupation,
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
WHERE {{IDENT_FILTER}}
  {{DESK_FILTER}}
ORDER BY course_event_start_date ASC NULLS LAST, registration_date ASC
