import { Puzzle } from 'lucide-react';

import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { useT } from '../../i18n';
import { answerConfirm } from '../../lib/actions';
import { useChat } from '../../stores/chat';

/**
 * Suppression d'un skill demandée par le modèle (outil delete_skill,
 * ChatService._confirm_tool) : le moteur attend la réponse ; Échap ou fermeture
 * valent un refus. Pour un message du téléphone, il peut aussi répondre : la
 * première réponse l'emporte.
 */
export function ConfirmDeleteSkillDialog() {
  const t = useT();
  const confirm = useChat((state) => state.confirm);
  if (!confirm || confirm.kind !== 'delete_skill') return null;
  const answer = (accepted: boolean) => void answerConfirm(confirm.confirm_id, accepted);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) answer(false);
      }}
      title={t('chat.confirmSkill.title', { name: confirm.name })}
      description={t('chat.confirmSkill.description')}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)} autoFocus>
            {t('chat.confirmDelete.no')}
          </Button>
          <Button variant="danger" onClick={() => answer(true)}>
            {t('chat.confirmDelete.yes')}
          </Button>
        </>
      }
    >
      <div className="rounded-md border border-line bg-bg px-3 py-2">
        <div className="flex items-center gap-2 font-medium text-fg">
          <Puzzle size={14} className="shrink-0 text-accent" />
          <span className="min-w-0 truncate font-mono text-sm">{confirm.name}</span>
        </div>
        {confirm.description ? (
          <p className="mt-1 text-sm text-fg-2">{confirm.description}</p>
        ) : null}
      </div>
    </Dialog>
  );
}

/**
 * Suppression d'un fichier demandée par un outil (on_delete_confirm) : le
 * moteur attend la réponse. Échap ou fermeture valent un refus, comme dans Tk.
 */
export function ConfirmDeleteDialog() {
  const t = useT();
  const confirm = useChat((state) => state.confirm);
  if (!confirm || confirm.kind !== 'delete_file') return null;
  const answer = (accepted: boolean) => void answerConfirm(confirm.confirm_id, accepted);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) answer(false);
      }}
      title={t('chat.confirmDelete.title')}
      description={t('chat.confirmDelete.description')}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)} autoFocus>
            {t('chat.confirmDelete.no')}
          </Button>
          <Button variant="danger" onClick={() => answer(true)}>
            {t('chat.confirmDelete.yes')}
          </Button>
        </>
      }
    >
      <div className="rounded-md border border-line bg-bg px-3 py-2">
        <div className="font-medium text-fg">{confirm.name}</div>
        <div className="mt-0.5 font-mono text-xs break-all text-fg-2">{confirm.path}</div>
      </div>
    </Dialog>
  );
}
