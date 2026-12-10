import type { PlaybackPayload, VideoItem } from "./types";

const API_BASE = "/api";

function adminHeaders(apiKey: string): HeadersInit {
  return {
    "Content-Type": "application/json",
    "X-API-Key": apiKey,
  };
}

export async function listVideos(): Promise<VideoItem[]> {
  const res = await fetch(`${API_BASE}/videos`);
  if (!res.ok) throw new Error(`Failed to load videos (${res.status})`);
  const data = await res.json();
  return data.items ?? [];
}

export async function requestUploadUrl(
  apiKey: string,
  payload: {
    filename: string;
    content_type: string;
    file_size: number;
    title: string;
    description?: string;
    source_language: string;
  }
): Promise<{ video_id: string; upload_url: string; s3_key: string }> {
  const res = await fetch(`${API_BASE}/videos/upload-url`, {
    method: "POST",
    headers: adminHeaders(apiKey),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Upload URL failed (${res.status})`);
  }
  return res.json();
}

export function uploadFileWithProgress(
  uploadUrl: string,
  file: File,
  onProgress: (pct: number) => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", uploadUrl, true);
    xhr.setRequestHeader("Content-Type", file.type || "video/mp4");
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new Error(`S3 upload failed with status ${xhr.status}`));
    };
    xhr.onerror = () => reject(new Error("Network error during S3 upload"));
    xhr.send(file);
  });
}

export async function confirmUpload(
  apiKey: string,
  videoId: string,
  meta?: { duration?: number; source_width?: number; source_height?: number }
): Promise<void> {
  const res = await fetch(`${API_BASE}/videos/confirm-upload`, {
    method: "POST",
    headers: adminHeaders(apiKey),
    body: JSON.stringify({ video_id: videoId, ...meta }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Confirm upload failed (${res.status})`);
  }
}

export async function retryProcessing(apiKey: string, videoId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/videos/${videoId}/retry`, {
    method: "POST",
    headers: adminHeaders(apiKey),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Retry failed (${res.status})`);
  }
}

export async function fetchPlaybackInfo(videoId: string): Promise<PlaybackPayload> {
  const res = await fetch(`${API_BASE}/videos/${videoId}/play`, {
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Playback authorization failed (${res.status})`);
  }
  return res.json();
}

export async function savePlaybackProgress(
  videoId: string,
  playbackPosition: number,
  completed: boolean
): Promise<void> {
  await fetch(`${API_BASE}/videos/${videoId}/progress`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ playback_position: playbackPosition, completed }),
  }).catch(() => {});
}
