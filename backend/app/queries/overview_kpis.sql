SELECT
    COUNT(DISTINCT global_event_id) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_GENERAL_COURSE_IDS}})
    ) AS ip_general_courses,
    COALESCE(SUM(total_registered_participants) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_GENERAL_COURSE_IDS}})
    ), 0) AS ip_general_participants,
    COUNT(DISTINCT global_event_id) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_VACATION_COURSE_IDS}})
    ) AS ip_vacation_courses,
    COALESCE(SUM(total_registered_participants) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_VACATION_COURSE_IDS}})
    ), 0) AS ip_vacation_participants,
    COUNT(DISTINCT global_event_id) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_COMBINED_COURSE_IDS}})
    ) AS ip_combined_courses,
    COALESCE(SUM(total_registered_participants) FILTER (
        WHERE desk_id = {{CHILD_TEEN_DESK_ID}} AND course_type_code::text IN ({{IP_COMBINED_COURSE_IDS}})
    ), 0) AS ip_combined_participants,
    COUNT(DISTINCT global_event_id) FILTER (
        WHERE desk_id = {{HP_DESK_ID}}
    ) AS hp_courses,
    COALESCE(SUM(total_registered_participants) FILTER (
        WHERE desk_id = {{HP_DESK_ID}}
    ), 0) AS hp_participants,
    COUNT(DISTINCT global_event_id) FILTER (
        WHERE desk_id = {{DESK_27_ID}}
    ) AS desk_27_courses,
    COALESCE(SUM(total_registered_participants) FILTER (
        WHERE desk_id = {{DESK_27_ID}}
    ), 0) AS desk_27_participants
FROM v_llm_secure_event_summary
WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
  AND event_start_date >= (CURRENT_DATE - INTERVAL '3 months')
  AND event_start_date <= CURRENT_DATE
