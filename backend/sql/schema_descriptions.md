# Schema Descriptions for LangChain4j SQL Generation

Add business definitions, enum meanings, or join notes below. This file is automatically appended to the live database schema context sent to your LangChain4j endpoint.

## Views & Tables
- `v_llm_secure_event_summary`: Course/event-level summary guarded by `app.desk_ids`. Key columns: `program_id` (UI event ID), `course_event_name`, `course_label`, `course_category`, `event_status`, `event_start_date`, `event_end_date`, `event_district`, `event_state`, `apex_name`, `desk_id`, `desk_name`, `total_registered_participants`, `new_participants_count`, `repeat_participants_count`.
- `v_llm_secure_teacher_performance`: Teacher-event level metrics guarded by `app.desk_ids`. Key columns: `teacher_code`, `teacher_name`, `employment_type` (full-time/part-time/volunteer), `teacher_status`, `course_name`, `course_type`, `event_start_date`, `event_district`, `event_state`, `apex_name`, `program_id`, `participants_attended`, `desk_id`, `desk_name`.
- `v_llm_participant_registrations`: Participant registration & payment history. Key columns: `global_participant_id`, `participant_name`, `participant_email`, `participant_age`, `participant_district`, `participant_state`, `registration_date`, `participant_status`, `program_id`, `course_event_name`, `course_event_start_date`, `transaction_status`, `apex_name`, `desk_id`.
- `temp_course_id_mapping`: Course type lookup (`id`, `label`, `value`, `name`, `refresh_date`).
