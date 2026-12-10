import React, { useCallback, useEffect, useState } from "react";
import {
  confirmUpload,
  fetchPlaybackInfo,
  listVideos,
  requestUploadUrl,
  retryProcessing,
  uploadFileWithProgress,
} from "../api";
import type { PlaybackPayload, VideoItem } from "../types";
import { VideoPlayer } from "./VideoPlayer";

const LANGUAGES = ["en-US", "en-GB", "ta-IN", "hi-IN", "es-ES", "fr-FR", "de-DE", "ja-JP"];

export const AdminDashboard: React.FC = () => {
  const [adminKey, setAdminKey] = useState("dev-admin-key-change-in-production");
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [sourceLanguage, setSourceLanguage] = useState("en-US");
  const [file, setFile] = useState<File | null>(null);
  const [uploadPct, setUploadPct] = useState<number>(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activePlayback, setActivePlayback] = useState<PlaybackPayload | null>(null);

  const refreshVideos = useCallback(async () => {
    try {
      const items = await listVideos();
      setVideos(items);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    refreshVideos();
    const timer = setInterval(refreshVideos, 5000);
    return () => clearInterval(timer);
  }, [refreshVideos]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !title.trim()) {
      setError("Please provide a title and select a video file.");
      return;
    }

    setBusy(true);
    setError(null);
    setMessage(null);
    setUploadPct(0);

    try {
      const { video_id, upload_url } = await requestUploadUrl(adminKey, {
        filename: file.name,
        content_type: file.type || "video/mp4",
        file_size: file.size,
        title: title.trim(),
        description: description.trim() || undefined,
        source_language: sourceLanguage,
      });

      await uploadFileWithProgress(upload_url, file, setUploadPct);
      await confirmUpload(adminKey, video_id);

      setMessage(`Uploaded and queued video ${video_id}`);
      setTitle("");
      setDescription("");
      setFile(null);
      await refreshVideos();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handlePlay = async (videoId: string) => {
    setError(null);
    try {
      const payload = await fetchPlaybackInfo(videoId);
      setActivePlayback(payload);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleRetry = async (videoId: string) => {
    setError(null);
    try {
      await retryProcessing(adminKey, videoId);
      await refreshVideos();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="container">
      <header className="top-bar">
        <div>
          <h1>AWS Video Stream</h1>
          <p className="subtitle">AWS Elemental MediaConvert + Amazon Transcribe + CloudFront OAC</p>
        </div>
        <label className="api-key-box">
          Admin API Key:
          <input
            type="password"
            value={adminKey}
            onChange={(e) => setAdminKey(e.target.value)}
            placeholder="X-API-Key"
          />
        </label>
      </header>

      {error && <div className="error-banner">{error}</div>}
      {message && <div className="success-banner">{message}</div>}

      {activePlayback && (
        <VideoPlayer playback={activePlayback} onClose={() => setActivePlayback(null)} />
      )}

      <section className="card">
        <h2>Upload Video</h2>
        <form onSubmit={handleUpload} className="upload-form">
          <div className="form-row">
            <input
              type="text"
              placeholder="Video Title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
            <select value={sourceLanguage} onChange={(e) => setSourceLanguage(e.target.value)}>
              {LANGUAGES.map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>
          </div>
          <textarea
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
          />
          <div className="form-row">
            <input
              type="file"
              accept=".mp4,.mov,.mkv,.webm,video/*"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              required
            />
            <button type="submit" disabled={busy} className="btn-primary">
              {busy ? `Uploading (${uploadPct}%)...` : "Upload to S3"}
            </button>
          </div>
          {busy && (
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${uploadPct}%` }} />
            </div>
          )}
        </form>
      </section>

      <section className="card">
        <div className="section-header">
          <h2>Videos ({videos.length})</h2>
          <button className="btn-secondary" onClick={refreshVideos}>
            Refresh
          </button>
        </div>

        <div className="video-list">
          {videos.map((v) => (
            <div key={v.id} className="video-row">
              <div className="video-info">
                <strong>{v.title}</strong>
                <span className="meta">
                  ID: {v.id} | Lang: {v.source_language} | Size: {(v.original_file_size / 1024).toFixed(1)} KB
                </span>
                {v.job && (
                  <span className="meta">
                    MediaConvert: <b>{v.job.video_status}</b> | Transcribe/Subtitles:{" "}
                    <b>{v.job.subtitle_status}</b>
                  </span>
                )}
                {v.job?.error_message && <span className="error-text">{v.job.error_message}</span>}
              </div>

              <div className="video-actions">
                <span className={`badge badge-${v.processing_status.toLowerCase()}`}>
                  {v.processing_status.replaceAll("_", " ")}
                </span>
                {v.processing_status === "READY" && (
                  <button className="btn-primary" onClick={() => handlePlay(v.id)}>
                    Play HLS
                  </button>
                )}
                {v.processing_status === "FAILED" && (
                  <button className="btn-secondary" onClick={() => handleRetry(v.id)}>
                    Retry
                  </button>
                )}
              </div>
            </div>
          ))}
          {videos.length === 0 && <p className="meta">No videos uploaded yet.</p>}
        </div>
      </section>
    </div>
  );
};
