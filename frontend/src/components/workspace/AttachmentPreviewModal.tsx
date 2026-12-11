import {
  AlertCircle,
  Download,
  FileText,
  Image as ImageIcon,
  Loader2,
  ShieldAlert,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

import { apiClient, ApiClientError } from "../../api/client";
import type { AttachmentPublicMetadata } from "../../api/types";
import { formatBytes } from "../../utils/format";

const RASTER_IMAGE_EXTS = new Set([".png", ".jpg", ".jpeg", ".webp"]);

export type SafePreviewKind = "raster_image" | "pdf" | "text" | "none";

export function getSafePreviewKind(attachment: AttachmentPublicMetadata): SafePreviewKind {
  if (!attachment.exists || !attachment.preview_url) {
    return "none";
  }
  const ext = attachment.extension.toLowerCase();
  const mime = (attachment.preview_content_type ?? "").toLowerCase();

  // Never render SVG inline as executable SVG or HTML.
  if (ext === ".svg" || mime.includes("svg") || mime.includes("html")) {
    return "none";
  }
  if (RASTER_IMAGE_EXTS.has(ext) && mime.startsWith("image/")) {
    return "raster_image";
  }
  if (ext === ".pdf" && mime.startsWith("application/pdf")) {
    return "pdf";
  }
  if (ext === ".txt" && mime.startsWith("text/plain")) {
    return "text";
  }
  return "none";
}

interface AttachmentPreviewModalProps {
  attachment: AttachmentPublicMetadata | null;
  onClose: () => void;
}

export function AttachmentPreviewModal({ attachment, onClose }: AttachmentPreviewModalProps) {
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [textContent, setTextContent] = useState<string | null>(null);

  const previewKind = attachment ? getSafePreviewKind(attachment) : "none";
  const directUrl =
    attachment && attachment.preview_url
      ? apiClient.resolveAttachmentUrl(attachment.preview_url)
      : null;

  useEffect(() => {
    if (!attachment) {
      return;
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [attachment, onClose]);

  useEffect(() => {
    let active = true;
    let createdObjectUrl: string | null = null;

    setErrorMsg(null);
    setPdfBlobUrl(null);
    setTextContent(null);

    if (!attachment || !attachment.preview_url) {
      setLoading(false);
      return;
    }

    const kind = getSafePreviewKind(attachment);
    if (kind !== "pdf" && kind !== "text") {
      setLoading(false);
      return;
    }

    setLoading(true);
    apiClient
      .fetchAttachmentBlob(attachment.preview_url)
      .then(async ({ blob }) => {
        if (!active) {
          return;
        }
        if (kind === "pdf") {
          const typedBlob = new Blob([blob], { type: "application/pdf" });
          createdObjectUrl = URL.createObjectURL(typedBlob);
          setPdfBlobUrl(createdObjectUrl);
        } else {
          const text = await blob.text();
          if (active) {
            setTextContent(text);
          }
        }
      })
      .catch((err: unknown) => {
        if (!active) {
          return;
        }
        if (err instanceof ApiClientError) {
          setErrorMsg(`[${err.errorCode}] ${err.message}`);
        } else {
          setErrorMsg("Unable to load attachment preview.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      if (createdObjectUrl) {
        URL.revokeObjectURL(createdObjectUrl);
      }
    };
  }, [attachment]);

  if (!attachment) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="attachment-preview-title"
    >
      <div
        className="fixed inset-0 bg-slate-900/50"
        onClick={onClose}
        aria-hidden="true"
      />
      <div className="relative z-10 flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs text-[#64748B]">
              {previewKind === "raster_image" ? (
                <ImageIcon className="h-3.5 w-3.5 text-[#0F2942]" aria-hidden="true" />
              ) : (
                <FileText className="h-3.5 w-3.5 text-[#0F2942]" aria-hidden="true" />
              )}
              <span className="font-mono-code">
                {attachment.attachment_type} ({attachment.extension || "file"})
              </span>
              {attachment.size_bytes !== null ? (
                <span className="vc-tabular">· {formatBytes(attachment.size_bytes)}</span>
              ) : null}
              {attachment.preview_content_type ? (
                <span className="font-mono-code hidden sm:inline">
                  · {attachment.preview_content_type}
                </span>
              ) : null}
            </div>
            <h2
              id="attachment-preview-title"
              className="font-mono-code mt-0.5 truncate text-sm font-semibold text-[#0F2942]"
            >
              {attachment.display_name}
            </h2>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {directUrl ? (
              <a
                href={directUrl}
                target="_blank"
                rel="noopener noreferrer"
                download={attachment.display_name}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Download
              </a>
            ) : null}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close attachment preview"
              className="rounded-md border border-[#E2E8F0] bg-white p-1.5 text-[#475569] hover:bg-slate-100"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-auto bg-slate-50 p-4">
          {loading ? (
            <div className="flex min-h-[300px] items-center justify-center gap-2 text-xs text-[#64748B]">
              <Loader2 className="h-4 w-4 animate-spin text-[#0F2942]" aria-hidden="true" />
              <span>Loading attachment preview…</span>
            </div>
          ) : errorMsg ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          ) : previewKind === "raster_image" && directUrl ? (
            <div className="flex justify-center">
              <img
                src={directUrl}
                alt={attachment.display_name}
                className="max-h-[70vh] max-w-full rounded border border-[#E2E8F0] bg-white object-contain shadow-sm"
              />
            </div>
          ) : previewKind === "pdf" && pdfBlobUrl ? (
            <iframe
              title={attachment.display_name}
              src={pdfBlobUrl}
              className="h-[72vh] w-full rounded border border-[#E2E8F0] bg-white"
            />
          ) : previewKind === "text" && textContent !== null ? (
            <pre className="font-mono-code max-h-[70vh] overflow-auto whitespace-pre-wrap rounded border border-[#E2E8F0] bg-white p-4 text-xs leading-relaxed text-[#0F172A]">
              {textContent}
            </pre>
          ) : (
            <div className="flex items-start gap-2.5 rounded-md border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
              <div>
                <p className="font-semibold">Inline preview disabled for this file type</p>
                <p className="mt-1 text-amber-900">
                  For security, uploaded SVG and non-previewable files are never rendered inline
                  as executable markup. Use the Download button above to inspect the raw file.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
