import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import type { Config } from "./types";

const IMAGES = /\.(jpe?g|png|webp|heic|heif)$/i;
const VIDEOS = /\.(mp4|m4v|mov|webm)$/i;
const ACCEPT = ".jpg,.jpeg,.png,.webp,.heic,.heif,.mp4,.m4v,.mov,.webm,image/jpeg,image/png,image/webp,image/heic,image/heif,video/mp4,video/quicktime,video/webm";

const size = (bytes: number) => (bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`);
const isVideo = (f: File) => f.type.startsWith("video/") || VIDEOS.test(f.name);

/** Returns a message if the file cannot be checked. The server checks again. */
function refuse(file: File, config: Config): string | null {
  const video = isVideo(file);
  if (!video && !file.type.startsWith("image/") && !IMAGES.test(file.name))
    return "That file type is not supported. Use JPG, PNG, WEBP, HEIC, MP4, MOV or WEBM.";
  if (!config.heic && /\.(heic|heif)$/i.test(file.name)) return "This server cannot read HEIC photos. Export it as a JPG first.";
  const limit = video ? config.max_video_mb : config.max_image_mb;
  if (file.size > limit * 1048576)
    return `This file is ${size(file.size)}. ${video ? "Videos" : "Images"} can be up to ${limit} MB.`;
  return file.size === 0 ? "That file is empty." : null;
}

export function Picker({ config, onStart }: { config: Config; onStart: (input: File | string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [linkProblem, setLinkProblem] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const choose = (chosen: File | null | undefined) => {
    if (!chosen) return;
    const reason = refuse(chosen, config);
    setProblem(reason);
    setFile(reason ? null : chosen);
  };

  // Pasting a copied picture works too.
  useEffect(() => {
    const paste = (e: ClipboardEvent) => choose(e.clipboardData?.files[0]);
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  });

  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    choose(e.dataTransfer.files[0]);
  };

  const submitLink = (e: FormEvent) => {
    e.preventDefault();
    const link = url.trim();
    if (!/^(https?:\/\/)?[^\s/.]+\.[^\s]+$/i.test(link)) {
      setLinkProblem("Paste the full address of a video, starting with https://");
      return;
    }
    onStart(link);
  };

  return (
    <>
      <div className={`drop${over ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)} onDrop={drop}>
        <div className="drop-inner">
        <input ref={input} type="file" accept={ACCEPT} hidden aria-hidden="true"
          onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
        {file ? (
          <div className="chosen">
            <Preview file={file} />
            <div>
              <p><code>{file.name}</code></p>
              <p className="muted">{isVideo(file) ? "Video" : "Image"}, {size(file.size)}</p>
              {file.size > 80 * 1048576 && <p className="muted">Large file. The upload may take a while.</p>}
              <div className="actions">
                <button className="primary" autoFocus onClick={() => onStart(file)}>Analyze</button>
                <button className="quiet" onClick={() => input.current?.click()}>Choose another</button>
              </div>
            </div>
          </div>
        ) : (
          <>
            <button className="primary big" onClick={() => input.current?.click()}>Choose a photo or video</button>
            <p className="drag-hint">{over ? "Let go to add it" : "or drop it here"}</p>
            <p className="muted">
              JPG, PNG, WEBP{config.heic && ", HEIC"} up to {config.max_image_mb} MB. MP4, MOV, WEBM up to {config.max_video_mb} MB.
            </p>
          </>
        )}
        {problem && <p className="problem" role="alert"><strong>File not added.</strong> {problem}</p>}
        </div>
      </div>

      {config.links && (
        <form className="link" onSubmit={submitLink} noValidate>
          <label htmlFor="link">Paste video link</label>
          <div className="link-row">
            <input id="link" type="url" inputMode="url" autoComplete="off" placeholder="https://" value={url}
              aria-invalid={!!linkProblem} aria-describedby="link-help"
              onChange={(e) => { setUrl(e.target.value); setLinkProblem(null); }} />
            <button className="primary">Analyze link</button>
          </div>
          {linkProblem && <p className="problem" role="alert"><strong>Link not checked.</strong> {linkProblem}</p>}
          <p className="muted" id="link-help">
            {config.sites
              ? `Works best with direct video files, up to ${config.max_link_minutes} minutes. YouTube, TikTok and Instagram often block downloads. `
              : `Direct links to MP4, MOV or WEBM files, up to ${config.max_link_minutes} minutes. `}
            Uploading the original file gives the best results.
          </p>
        </form>
      )}
    </>
  );
}

function Preview({ file }: { file: File }) {
  const [src, setSrc] = useState<string>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const link = URL.createObjectURL(file);
    setSrc(link);
    setFailed(false);
    return () => URL.revokeObjectURL(link);
  }, [file]);
  // Most browsers cannot show HEIC. The server still can.
  if (!src || failed) return <div className="preview blank">No preview</div>;
  return isVideo(file)
    ? <video className="preview" src={src} muted playsInline preload="metadata" onError={() => setFailed(true)} />
    : <img className="preview" src={src} alt="The file you chose" onError={() => setFailed(true)} />;
}
