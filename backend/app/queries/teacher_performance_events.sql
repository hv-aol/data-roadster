SELECT
    v.teacher_code,
    v.teacher_name,
    v.program_id,
    v.course_name AS course_event_name,
    v.course_type AS course_type_id,
    COALESCE(cm.course_name, v.course_type) AS course_type_name,
    v.event_start_date,
    v.event_city,
    v.event_district,
    v.event_state,
    v.apex_name,
    v.desk_id,
    v.desk_name,
    v.participants_attended
FROM v_llm_secure_teacher_performance v
LEFT JOIN llm_course_id_mapping cm
  ON v.course_type::text = cm.course_type_id::text
 AND v.desk_id = cm.desk_id
WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
  AND {{WHERE_CLAUSE}}
ORDER BY v.event_start_date DESC
LIMIT 1000000
