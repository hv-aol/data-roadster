SELECT
    global_contact_id,
    MAX(participant_name) AS participant_name,
    MAX(participant_email) AS participant_email,
    MAX(participant_phone) AS participant_phone,
    MAX(participant_district) AS participant_district,
    MAX(participant_state) AS participant_state,
    MAX(participant_age) AS participant_age,
    COUNT(DISTINCT global_event_id) AS total_courses,
    MIN(course_event_start_date) AS first_course_date,
    MAX(course_event_start_date) AS latest_course_date
FROM v_llm_participant_registrations
WHERE {{WHERE_CLAUSE}}
GROUP BY global_contact_id
ORDER BY total_courses DESC, participant_name ASC
LIMIT 30
