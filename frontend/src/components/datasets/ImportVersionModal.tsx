import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, datasetsApi } from '@/lib/api';
import { isTextFormat, suggestNextDatasetVersion } from '@/lib/datasets';
import { isValidVersion } from '@/lib/models';
import { formatBytes } from '@/lib/format';
import type { DatasetDetail, DatasetVersion } from '@/lib/types';

type FieldKey = 'file' | 'version' | 'text_field' | 'notes';
type Errors = Partial<Record<FieldKey, string>>;

export function ImportVersionModal({
  open,
  dataset,
  maxUploadBytes,
  onClose,
  onImported,
}: {
  open: boolean;
  dataset: DatasetDetail;
  maxUploadBytes: number | null;
  onClose: () => void;
  onImported: (version: DatasetVersion) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [version, setVersion] = useState('v0.1');
  const [textField, setTextField] = useState('text');
  const [notes, setNotes] = useState('');
  const [fileInputKey, setFileInputKey] = useState(0);
  const [errors, setErrors] = useState<Errors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setFile(null);
    setVersion(suggestNextDatasetVersion(dataset.versions));
    setTextField('text');
    setNotes('');
    setFileInputKey((key) => key + 1);
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, dataset]);

  const clearError = (field: FieldKey) => {
    if (errors[field]) {
      setErrors((current) => ({ ...current, [field]: undefined }));
    }
    setGeneralError(null);
  };

  const textOnly = file ? isTextFormat(file.name) : false;

  const validate = (): boolean => {
    const next: Errors = {};
    if (!file) {
      next.file = 'Choose a file to import.';
    }
    if (!isValidVersion(version)) {
      next.version = 'Use 1 to 24 characters: letters, numbers, dots, hyphens, or underscores.';
    }
    const cleanField = textField.trim();
    if (!textOnly && cleanField.length > 80) {
      next.text_field = 'Text field must be 80 characters or fewer.';
    }
    if (notes.trim().length > 2000) {
      next.notes = 'Notes must be 2000 characters or fewer.';
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    if (!validate() || !file) {
      return;
    }
    setPending(true);
    try {
      const imported = await datasetsApi.importVersion(dataset.id, {
        file,
        version: version.trim(),
        text_field: textOnly ? undefined : textField.trim() || undefined,
        notes: notes.trim() || undefined,
      });
      onImported(imported);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        const otherMessages: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field === 'file' || field === 'version' || field === 'text_field' || field === 'notes') {
            mapped[field] = message;
          } else {
            otherMessages.push(message);
          }
        }
        setErrors(mapped);
        if (otherMessages.length > 0) {
          setGeneralError(otherMessages[0]);
        } else if (Object.keys(mapped).length === 0) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The file could not be imported. Check that the API is running and try again.');
      }
    } finally {
      setPending(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title="Import dataset version"
      description={`Upload a source file to ${dataset.name}. The original file is stored unchanged in the artifact store and parsed on the server.`}
      dismissible={!pending}
      footer={
        <>
          <Button
            variant="secondary"
            onClick={() => {
              if (!pending) onClose();
            }}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" form="import-version-form" loading={pending}>
            {pending ? 'Importing…' : 'Import version'}
          </Button>
        </>
      }
    >
      <form id="import-version-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <Field
          label="Source file"
          error={errors.file ?? undefined}
          hint={`UTF-8 only. TXT, JSONL (.ndjson), CSV, or JSON. Maximum ${maxUploadBytes ? formatBytes(maxUploadBytes) : 'upload limit from server configuration'}.`}
        >
          <input
            key={fileInputKey}
            type="file"
            accept=".txt,.jsonl,.ndjson,.csv,.json,text/plain,application/json,text/csv"
            onChange={(event) => {
              const selected = event.target.files?.[0] ?? null;
              setFile(selected);
              clearError('file');
            }}
            className="block w-full cursor-pointer rounded-md border border-line bg-canvas text-[12.5px] text-muted file:mr-3 file:cursor-pointer file:border-0 file:border-r file:border-line file:bg-raised file:px-3 file:py-2 file:text-[12px] file:font-medium file:text-ink hover:file:bg-overlay"
            aria-invalid={errors.file ? true : undefined}
          />
        </Field>

        <Field label="Version label" error={errors.version} hint="Each import creates a new immutable version.">
          <Input
            value={version}
            onChange={(event) => {
              setVersion(event.target.value);
              clearError('version');
            }}
            maxLength={24}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className="max-w-[220px] font-mono text-[12.5px]"
          />
        </Field>

        <Field
          label="Text field"
          optional
          error={errors.text_field}
          hint={
            textOnly
              ? 'TXT files use one record per non-empty line. This field is ignored for TXT.'
              : 'Field or column that holds the text. JSONL and JSON default to "text". CSV reads this column by header name.'
          }
        >
          <Input
            value={textOnly ? '' : textField}
            onChange={(event) => {
              setTextField(event.target.value);
              clearError('text_field');
            }}
            placeholder={textOnly ? 'Not used for TXT' : 'text'}
            maxLength={80}
            disabled={textOnly}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className="font-mono text-[12.5px]"
          />
        </Field>

        <Field label="Notes" optional error={errors.notes}>
          <Textarea
            value={notes}
            onChange={(event) => {
              setNotes(event.target.value);
              clearError('notes');
            }}
            placeholder="Source, license, collection date, or processing notes."
            maxLength={2000}
          />
        </Field>

        <div className="rounded-md border border-line bg-raised/50 px-3 py-2.5 text-[11.5px] leading-5 text-faint">
          <p>· Blank lines or blank values are counted as empty and are not stored as records.</p>
          <p>· Rows that cannot be parsed are counted as malformed, with up to 20 examples kept.</p>
          <p>· Exact duplicates after whitespace normalization are flagged and excluded from splits.</p>
        </div>
      </form>
    </Modal>
  );
}
