SELECT
    (SELECT COUNT(*) FROM v_llm_secure_event_summary) AS total_events,
    (SELECT COUNT(*) FROM v_llm_secure_event_summary WHERE LOWER(event_status) = 'ongoing') AS ongoing_events,
    (SELECT COUNT(*) FROM v_llm_secure_event_summary WHERE LOWER(event_status) = 'upcoming') AS upcoming_events,
    (SELECT COUNT(DISTINCT teacher_code) FROM v_llm_secure_teacher_performance) AS total_teachers,
    (SELECT COUNT(DISTINCT teacher_code) FROM v_llm_secure_teacher_performance WHERE LOWER(employment_type) LIKE '%volunteer%' OR LOWER(employment_type) LIKE '%part%') AS part_time_or_volunteer_teachers,
    (SELECT COUNT(DISTINCT teacher_code) FROM v_llm_secure_teacher_performance WHERE LOWER(employment_type) LIKE '%full%') AS full_time_teachers,
    (SELECT COALESCE(SUM(total_registered_participants), 0) FROM v_llm_secure_event_summary) AS total_registrations,
    (SELECT COALESCE(SUM(new_participants_count), 0) FROM v_llm_secure_event_summary) AS total_new_participants,
    (SELECT COALESCE(SUM(repeat_participants_count), 0) FROM v_llm_secure_event_summary) AS total_repeat_participants
