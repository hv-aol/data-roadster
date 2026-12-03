WITH event_stats AS (
    SELECT
        COUNT(*) AS total_events,
        COUNT(*) FILTER (WHERE event_start_date <= CURRENT_DATE AND COALESCE(event_end_date, event_start_date) >= CURRENT_DATE) AS ongoing_events,
        COUNT(*) FILTER (WHERE event_start_date > CURRENT_DATE) AS upcoming_events,
        COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
        COALESCE(SUM(new_participants_count), 0) AS total_new_participants,
        COALESCE(SUM(repeat_participants_count), 0) AS total_repeat_participants
    FROM v_llm_secure_event_summary
    WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
      AND event_start_date >= (CURRENT_DATE - INTERVAL '1 year')
),
teacher_stats AS (
    SELECT
        COUNT(DISTINCT teacher_code) AS total_teachers,
        COUNT(DISTINCT teacher_code) FILTER (WHERE REPLACE(LOWER(COALESCE(employment_type, '')), ' ', '') = 'parttime') AS part_time_or_volunteer_teachers,
        COUNT(DISTINCT teacher_code) FILTER (WHERE REPLACE(LOWER(COALESCE(employment_type, '')), ' ', '') = 'fulltime') AS full_time_teachers
    FROM v_llm_secure_teacher_performance
    WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
      AND event_start_date >= (CURRENT_DATE - INTERVAL '1 year')
)
SELECT
    e.total_events,
    e.ongoing_events,
    e.upcoming_events,
    t.total_teachers,
    t.part_time_or_volunteer_teachers,
    t.full_time_teachers,
    e.total_registrations,
    e.total_new_participants,
    e.total_repeat_participants
FROM event_stats e
CROSS JOIN teacher_stats t
