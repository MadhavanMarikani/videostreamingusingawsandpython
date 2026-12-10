"""Initial MySQL / SQLAlchemy schema reference DDL."""

INITIAL_MYSQL_DDL = """
CREATE TABLE IF NOT EXISTS videos (
    id VARCHAR(64) PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    description TEXT NULL,
    original_s3_key VARCHAR(512) NOT NULL,
    hls_s3_prefix VARCHAR(512) NULL,
    cloudfront_path VARCHAR(512) NULL,
    thumbnail_s3_key VARCHAR(512) NULL,
    duration DOUBLE NULL,
    original_file_size BIGINT NOT NULL,
    source_width INT NULL,
    source_height INT NULL,
    source_language VARCHAR(16) NOT NULL DEFAULT 'en-US',
    processing_status VARCHAR(32) NOT NULL DEFAULT 'UPLOADING',
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    INDEX ix_videos_processing_status (processing_status),
    INDEX ix_videos_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS video_processing_jobs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    video_id VARCHAR(64) NOT NULL UNIQUE,
    mediaconvert_job_id VARCHAR(128) NULL,
    transcribe_job_name VARCHAR(128) NULL,
    step_function_execution_arn VARCHAR(512) NULL,
    video_status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    subtitle_status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    error_message TEXT NULL,
    retry_count INT NOT NULL DEFAULT 0,
    mediaconvert_duration_sec DOUBLE NULL,
    transcribe_duration_sec DOUBLE NULL,
    subtitle_gen_duration_sec DOUBLE NULL,
    output_storage_bytes BIGINT NULL,
    started_at DATETIME(6) NULL,
    completed_at DATETIME(6) NULL,
    CONSTRAINT fk_jobs_video FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    INDEX ix_processing_jobs_mc (mediaconvert_job_id),
    INDEX ix_processing_jobs_tr (transcribe_job_name),
    INDEX ix_processing_jobs_status (video_status, subtitle_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS video_subtitles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    video_id VARCHAR(64) NOT NULL,
    language VARCHAR(16) NOT NULL,
    subtitle_s3_key VARCHAR(512) NOT NULL,
    format VARCHAR(16) NOT NULL DEFAULT 'vtt',
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    created_at DATETIME(6) NOT NULL,
    CONSTRAINT fk_subtitles_video FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    UNIQUE KEY uq_video_subtitle_lang (video_id, language)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS video_playback_progress (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(128) NOT NULL,
    video_id VARCHAR(64) NOT NULL,
    playback_position DOUBLE NOT NULL DEFAULT 0.0,
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at DATETIME(6) NOT NULL,
    CONSTRAINT fk_progress_video FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    UNIQUE KEY uq_user_video_progress (user_id, video_id),
    INDEX ix_progress_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""
