import { useCallback, useRef, useState, type DragEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  FileJson,
  FilePlus2,
  FileText,
  Image as ImageIcon,
  Loader2,
  Paperclip,
  Sparkles,
  Trash2,
  TriangleAlert,
  UploadCloud,
  X,
} from 'lucide-react';
import { api, ApiError } from '../api';
import { useToast } from '../components/Toast';
import { fmtBytes } from '../utils';
import { useI18n } from '../i18n';

const JSON_ACCEPT = '.json,application/json';
const ATTACH_ACCEPT = '.pdf,.png,.jpg,.jpeg,.svg,.txt';

interface AttachmentItem {
  id: string;
  file: File;
}

function fileIcon(filename: string) {
  const ext = filename.toLowerCase().split('.').pop() ?? '';
  if (['png', 'jpg', 'jpeg', 'svg'].includes(ext)) {
    return <ImageIcon className="h-4 w-4 text-sky-400" />;
  }
  if (ext === 'json') return <FileJson className="h-4 w-4 text-indigo-400" />;
  return <FileText className="h-4 w-4 text-slate-300" />;
}

export default function NewClaimPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const { t } = useI18n();

  const [formFile, setFormFile] = useState<File | null>(null);
  const [attachments, setAttachments] = useState<AttachmentItem[]>([]);
  const [draggingForm, setDraggingForm] = useState(false);
  const [draggingAtt, setDraggingAtt] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [error, setError] = useState<{ message: string; details?: string } | null>(null);

  const formInputRef = useRef<HTMLInputElement>(null);
  const attInputRef = useRef<HTMLInputElement>(null);

  const addAttachments = useCallback(
    (files: FileList | File[]) => {
      const accepted: AttachmentItem[] = [];
      const rejected: string[] = [];
      for (const file of Array.from(files)) {
        const ext = file.name.toLowerCase().split('.').pop() ?? '';
        if (['pdf', 'png', 'jpg', 'jpeg', 'svg', 'txt'].includes(ext)) {
          accepted.push({
            id: `${file.name}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            file,
          });
        } else {
          rejected.push(file.name);
        }
      }
      if (rejected.length > 0) {
        toast.push(t('new.rejected', { list: rejected.join(', ') }), 'warning');
      }
      setAttachments((prev) => [...prev, ...accepted]);
    },
    [toast, t],
  );

  const acceptFormFile = useCallback(
    (file: File | undefined | null) => {
      if (!file) return;
      if (!file.name.toLowerCase().endsWith('.json')) {
        setError({ message: t('new.errJson') });
        return;
      }
      setError(null);
      setFormFile(file);
    },
    [t],
  );

  const onFormDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDraggingForm(false);
    acceptFormFile(e.dataTransfer.files?.[0]);
  };

  const onAttDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDraggingAtt(false);
    if (e.dataTransfer.files?.length) addAttachments(e.dataTransfer.files);
  };

  const removeAttachment = (id: string) => {
    setAttachments((prev) => prev.filter((a) => a.id !== id));
  };

  const loadDemo = async () => {
    if (demoLoading || submitting) return;
    setError(null);
    setDemoLoading(true);
    try {
      const res = await api.createDemoClaim();
      toast.push(t('new.demoLoaded', { id: res.claim.claim_id }), 'success');
      window.dispatchEvent(new CustomEvent('vericlaim:refresh-count'));
      navigate(`/claims/${encodeURIComponent(res.claim.claim_id)}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({
          message: err.message,
          details: err.details !== undefined ? JSON.stringify(err.details, null, 2) : undefined,
        });
      } else {
        setError({ message: t('new.demoFail') });
      }
    } finally {
      setDemoLoading(false);
    }
  };

  const submit = async () => {
    if (submitting || demoLoading) return;
    if (!formFile) {
      setError({ message: t('new.errNoJson') });
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.createClaim(formFile, attachments.map((a) => a.file));
      toast.push(
        t('new.processed', {
          id: res.claim.claim_id,
          d: res.claim.decision ?? t('new.processingDecision'),
        }),
        'success',
      );
      window.dispatchEvent(new CustomEvent('vericlaim:refresh-count'));
      navigate(`/claims/${encodeURIComponent(res.claim.claim_id)}`);
    } catch (err) {
      if (err instanceof ApiError) {
        let detailsStr: string | undefined;
        if (err.details !== undefined) {
          detailsStr =
            typeof err.details === 'string' ? err.details : JSON.stringify(err.details, null, 2);
        }
        setError({
          message:
            err.status === 415
              ? t('new.err415', { m: err.message })
              : err.status === 413
                ? t('new.err413', { m: err.message })
                : err.message,
          details: detailsStr,
        });
        toast.push(t('new.failToast', { m: err.message }), 'error');
      } else {
        setError({ message: t('new.errNetwork') });
        toast.push(t('new.errNetwork'), 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const busy = submitting || demoLoading;

  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight ">{t('new.title')}</h1>
        <p className="mt-2 text-sm font-medium text-slate-400">{t('new.subtitle')}</p>
      </div>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl shadow-black/20">
        <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
          <FileJson className="h-4 w-4 text-indigo-400" />
          {t('new.formTitle')}
        </h2>
        <p className="mb-4 text-xs text-slate-500">
          {t('new.formDescPrefix')} <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-indigo-300">claim.json</code>{' '}
          {t('new.formDescFields')} <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">claim_id</code>, <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">incident</code>,{' '}
          <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">policy</code>.
        </p>
        <div
          role="button"
          tabIndex={0}
          aria-label={t('new.dropzoneAria')}
          onClick={() => formInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') formInputRef.current?.click();
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDraggingForm(true);
          }}
          onDragLeave={() => setDraggingForm(false)}
          onDrop={onFormDrop}
          className={`flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-all duration-200 ${
            draggingForm
              ? 'border-indigo-500 bg-indigo-500/10'
              : 'border-slate-700 bg-slate-950/50 hover:border-indigo-500/50 hover:bg-indigo-500/5'
          }`}
        >
          <UploadCloud className="h-10 w-10 text-indigo-400" />
          {formFile ? (
            <div className="flex items-center gap-3 text-sm">
              {fileIcon(formFile.name)}
              <span className="font-semibold text-slate-200">{formFile.name}</span>
              <span className="text-slate-500">({fmtBytes(formFile.size)})</span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setFormFile(null);
                  if (formInputRef.current) formInputRef.current.value = '';
                }}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-800 hover:text-rose-400"
                aria-label={t('new.removeForm')}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <>
              <p className="text-sm font-medium text-slate-300">{t('new.dropzone')}</p>
              <p className="text-xs text-slate-500">{t('new.dropzoneFmt')}</p>
            </>
          )}
          <input
            ref={formInputRef}
            type="file"
            accept={JSON_ACCEPT}
            className="hidden"
            onChange={(e) => acceptFormFile(e.target.files?.[0])}
          />
        </div>
      </section>

      <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl shadow-black/20">
        <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
          <Paperclip className="h-4 w-4 text-indigo-400" />
          {t('new.attTitle')}
        </h2>
        <p className="mb-4 text-xs text-slate-500">{t('new.attDesc')}</p>
        <div
          role="button"
          tabIndex={0}
          aria-label={t('new.attDropzoneAria')}
          onClick={() => attInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') attInputRef.current?.click();
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDraggingAtt(true);
          }}
          onDragLeave={() => setDraggingAtt(false)}
          onDrop={onAttDrop}
          className={`flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-8 text-center transition-all duration-200 ${
            draggingAtt
              ? 'border-indigo-500 bg-indigo-500/10'
              : 'border-slate-700 bg-slate-950/50 hover:border-indigo-500/50 hover:bg-indigo-500/5'
          }`}
        >
          <UploadCloud className="h-8 w-8 text-slate-400" />
          <p className="text-sm font-medium text-slate-300">{t('new.attDropzone')}</p>
          <input
            ref={attInputRef}
            type="file"
            accept={ATTACH_ACCEPT}
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) addAttachments(e.target.files);
              e.target.value = '';
            }}
          />
        </div>

        {attachments.length > 0 && (
          <ul className="mt-5 space-y-2.5">
            {attachments.map((a) => (
              <li
                key={a.id}
                className="group flex items-center gap-3 rounded-xl border border-slate-800 bg-slate-950/50 px-4 py-3 transition-colors hover:border-slate-700"
              >
                {fileIcon(a.file.name)}
                <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-200">{a.file.name}</span>
                <span className="text-xs font-mono tabular-nums text-slate-500">{fmtBytes(a.file.size)}</span>
                <button
                  type="button"
                  onClick={() => removeAttachment(a.id)}
                  className="rounded-lg p-1.5 text-slate-500 opacity-0 transition-all group-hover:opacity-100 hover:bg-slate-800 hover:text-rose-400"
                  aria-label={t('new.removeAtt', { n: a.file.name })}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
            <li className="pt-2 text-xs font-medium text-slate-500">
              {t('new.count', {
                n: attachments.length,
                s: fmtBytes(attachments.reduce((sum, a) => sum + a.file.size, 0)),
              })}
            </li>
          </ul>
        )}
      </section>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 backdrop-blur-sm">
          <div className="flex items-start gap-3">
            <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-rose-200">{error.message}</p>
              {error.details && (
                <pre className="mt-2 max-h-40 overflow-y-auto rounded-lg bg-slate-950/80 p-3 text-xs font-mono text-rose-300 ring-1 ring-inset ring-rose-500/20">
                  {error.details}
                </pre>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between pt-2">
        <button
          type="button"
          onClick={loadDemo}
          disabled={busy}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-800/50 px-5 py-3 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-70 disabled:hover:scale-100"
          title={t('new.demoTooltip')}
        >
          {demoLoading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t('new.demoLoading')}
            </>
          ) : (
            <>
              <Sparkles className="h-4 w-4 text-amber-400" aria-hidden />
              {t('new.demo')}
            </>
          )}
        </button>
        <button 
          type="button" 
          onClick={submit} 
          disabled={busy} 
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-70 disabled:hover:scale-100"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t('new.submitting')}
            </>
          ) : (
            <>
              <FilePlus2 className="h-4 w-4" aria-hidden />
              {t('new.submit')}
            </>
          )}
        </button>
      </div>

      {busy && (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-indigo-500/20 bg-indigo-950/30 px-4 py-3 text-sm font-medium text-indigo-300 backdrop-blur-sm">
          <PageLoaderSimple />
        </div>
      )}
    </div>
  );
}

function PageLoaderSimple() {
  const { t } = useI18n();
  return (
    <>
      <Loader2 className="h-4 w-4 animate-spin text-indigo-400" aria-hidden />
      <span>{t('new.pipelineInfo')}</span>
    </>
  );
}