export interface SubtitleTrack {
  id: number;
  video_id: string;
  language: string;
  subtitle_s3_key: string;
  format: string;
  status: string;
  url: string | null;
}

export interface ProcessingJob {
  video_id: string;
  processing_status: string;
  video_status: string;
  subtitle_status: string;
  mediaconvert_job_id: string | null;
  transcribe_job_name: string | null;
  error_message: string | null;
  retry_count: number;
  started_at: string | null;
  completed_at: string | null;
}

export interface VideoItem {
  id: string;
  title: string;
  description: string | null;
  original_s3_key: string;
  hls_s3_prefix: string | null;
  cloudfront_path: string | null;
  duration: number | null;
  original_file_size: number;
  source_language: string;
  processing_status: string;
  created_at: string;
  updated_at: string;
  subtitles: SubtitleTrack[];
  job: ProcessingJob | null;
}

export interface PlaybackPayload {
  video_id: string;
  title: string;
  master_playlist_url: string;
  thumbnail_url: string | null;
  subtitles: SubtitleTrack[];
  signed_cookies: Record<string, string>;
  resume_position_sec: number;
}
