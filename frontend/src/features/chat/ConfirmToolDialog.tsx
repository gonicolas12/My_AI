import { Plug, TriangleAlert } from 'lucide-react';

import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { useT } from '../../i18n';
import { answerConfirm } from '../../lib/actions';
import { useChat } from '../../stores/chat';

/**
 * Accord avant un outil de serveur MCP qui peut modifier quelque chose
 * (ChatService._confirm_tool) : le moteur attend la réponse. Échap ou
 * fermeture valent un refus. Pour un message du téléphone, la même demande
 * s'affiche sur le téléphone : la première réponse l'emporte.
 */
export function ConfirmToolDialog() {
  const t = useT();
  const confirm = useChat((state) => state.confirm);
  if (!confirm || confirm.kind !== 'mcp_tool') return null;
  const answer = (accepted: boolean, remember = false) =>
    void answerConfirm(confirm.confirm_id, accepted, remember);
  const args = Object.keys(confirm.arguments).length
    ? JSON.stringify(confirm.arguments, null, 2)
    : '';
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) answer(false);
      }}
      title={t('chat.confirmTool.title', { tool: confirm.title || confirm.tool })}
      description={t('chat.confirmTool.description', { server: confirm.server })}
      width={560}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)} autoFocus>
            {t('chat.confirmTool.deny')}
          </Button>
          <Button variant="secondary" onClick={() => answer(true, true)}>
            {t('chat.confirmTool.always')}
          </Button>
          <Button variant="primary" onClick={() => answer(true)}>
            {t('chat.confirmTool.allow')}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="rounded-md border border-line bg-bg px-3 py-2">
          <div className="flex items-center gap-2 font-medium text-fg">
            <Plug size={14} className="shrink-0 text-accent" />
            <span className="min-w-0 truncate font-mono text-sm">
              {confirm.server}__{confirm.tool}
            </span>
          </div>
          {confirm.description ? (
            <p className="mt-1 text-sm text-fg-2">{confirm.description}</p>
          ) : null}
        </div>
        {confirm.destructive ? (
          <p className="flex items-start gap-2 text-sm text-warning" role="alert">
            <TriangleAlert size={15} className="mt-0.5 shrink-0" />
            {t('chat.confirmTool.destructive')}
          </p>
        ) : null}
        {args ? (
          <div>
            <p className="mb-1 text-xs text-fg-3">{t('chat.confirmTool.arguments')}</p>
            <pre
              dir="ltr"
              className="max-h-48 overflow-auto rounded-md border border-line bg-bg-3 px-2.5 py-2 font-mono text-xs break-all whitespace-pre-wrap text-fg"
            >
              {args}
            </pre>
          </div>
        ) : null}
        {confirm.source === 'mobile' ? (
          <p className="text-xs text-fg-3">{t('chat.confirmTool.fromPhone')}</p>
        ) : null}
      </div>
    </Dialog>
  );
}
