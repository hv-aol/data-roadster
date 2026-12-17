SELECT
    global_event_id,
    program_id,
    COALESCE(course_type_id, course_type_code) AS course_type_id,
    course_event_name,
    COALESCE(course_name, course_label, course_type_code) AS course_type,
    course_category,
    event_status,
    event_start_date,
    event_end_date,
    event_language,
    apex_name,
    event_state,
    event_district,
    event_city,
    desk_id,
    desk_name,
    total_registered_participants,
    new_participants_count,
    repeat_participants_count
FROM v_llm_secure_event_summary
WHERE {{WHERE_CLAUSE}}
ORDER BY event_start_date DESC
LIMIT 1000000
