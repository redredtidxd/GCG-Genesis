import { useState, type FormEvent } from 'react';
import { Play } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Textarea } from '@/components/ui/Field';
import { ApiError, tokenizersApi } from '@/lib/api';
import { formatNumber } from '@/lib/format';
import type { TokenizerInspectResponse } from '@/lib/types';

const MAX_DISPLAY_ITEMS = 512;

export function TokenizerInspector({ tokenizerId, ready }: { tokenizerId: string; ready: boolean }) {
  const [text, setText] = useState('Hola mundo. Hello world.');
  const [result, setResult] = useState<TokenizerInspectResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const response = await tokenizersApi.inspect(tokenizerId, text);
      setResult(response);
    } catch (caught) {
      setResult(null);
      setError(caught instanceof ApiError ? caught.message : 'The sample could not be tokenized.');
    } finally {
      setPending(false);
    }
  };

  return (
    <section className="panel overflow-hidden" aria-labelledby="tokenizer-inspector-heading">
      <div className="flex min-h-[46px] flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
        <h2 id="tokenizer-inspector-heading" className="text-[13px] font-medium text-ink">
          Text inspection
        </h2>
        <Badge tone="outline">Real encoder execution</Badge>
      </div>
      <div className="space-y-4 px-5 py-4">
        {!ready ? (
          <Alert variant="info">Text inspection becomes available when this tokenizer version is ready.</Alert>
        ) : (
          <form onSubmit={(event) => void handleSubmit(event)} className="space-y-2.5">
            {error ? <Alert variant="error">{error}</Alert> : null}
            <Field
              label="Sample text"
              hint="Up to 20,000 characters. Encoding and decoding run against the stored tokenizer artifact."
            >
              <Textarea
                value={text}
                onChange={(event) => setText(event.target.value)}
                maxLength={20000}
                rows={3}
                placeholder="Type text to inspect…"
                className="font-mono text-[12.5px]"
              />
            </Field>
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-faint">{formatNumber(text.length)} characters</span>
              <Button type="submit" size="sm" loading={pending}>
                <Play size={13} aria-hidden="true" />
                Inspect text
              </Button>
            </div>
          </form>
        )}

        {result ? (
          <div className="space-y-3 border-t border-line pt-4" aria-live="polite">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">{formatNumber(result.token_count)} tokens</Badge>
              <span className="text-[11.5px] text-faint">Encoded by the actual tokenizer artifact</span>
            </div>
            <div>
              <p className="eyebrow">Original text</p>
              <p className="mt-1 whitespace-pre-wrap break-words rounded-md border border-line bg-canvas px-3 py-2 font-mono text-[12px] leading-5 text-subtle">
                {result.text || <span className="text-faint">(empty)</span>}
              </p>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="min-w-0">
                <p className="eyebrow">Token IDs</p>
                <div className="mt-1.5 max-h-[180px] overflow-y-auto rounded-md border border-line bg-canvas px-3 py-2">
                  {result.token_ids.length === 0 ? (
                    <span className="text-[12px] text-faint">No tokens</span>
                  ) : (
                    <div className="flex flex-wrap gap-1">
                      {result.token_ids.slice(0, MAX_DISPLAY_ITEMS).map((id, index) => (
                        <span
                          key={`${index}-${id}`}
                          className="rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-[11px] text-accent-bright"
                        >
                          {id}
                        </span>
                      ))}
                    </div>
                  )}
                  {result.token_ids.length > MAX_DISPLAY_ITEMS ? (
                    <p className="mt-2 text-[11px] text-faint">
                      Showing first {formatNumber(MAX_DISPLAY_ITEMS)} of {formatNumber(result.token_ids.length)} token IDs.
                    </p>
                  ) : null}
                </div>
              </div>
              <div className="min-w-0">
                <p className="eyebrow">Token pieces</p>
                <div className="mt-1.5 max-h-[180px] overflow-y-auto rounded-md border border-line bg-canvas px-3 py-2">
                  {result.pieces.length === 0 ? (
                    <span className="text-[12px] text-faint">No pieces</span>
                  ) : (
                    <div className="flex flex-wrap gap-1">
                      {result.pieces.slice(0, MAX_DISPLAY_ITEMS).map((piece, index) => (
                        <span
                          key={`${index}-${piece}`}
                          className="whitespace-pre rounded border border-line bg-raised px-1.5 py-0.5 font-mono text-[11px] text-subtle"
                        >
                          {piece === ' ' ? '␠' : piece}
                        </span>
                      ))}
                    </div>
                  )}
                  {result.pieces.length > MAX_DISPLAY_ITEMS ? (
                    <p className="mt-2 text-[11px] text-faint">
                      Showing first {formatNumber(MAX_DISPLAY_ITEMS)} of {formatNumber(result.pieces.length)} pieces.
                    </p>
                  ) : null}
                </div>
              </div>
            </div>
            <div>
              <p className="eyebrow">Decoded result</p>
              <p className="mt-1 whitespace-pre-wrap break-words rounded-md border border-line bg-canvas px-3 py-2 font-mono text-[12px] leading-5 text-subtle">
                {result.decoded || <span className="text-faint">(empty)</span>}
              </p>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
