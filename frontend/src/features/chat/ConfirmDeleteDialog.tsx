import { Puzzle, SquareTerminal, TriangleAlert } from 'lucide-react';

import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { useT } from '../../i18n';
import { answerConfirm } from '../../lib/actions';
import { useChat } from '../../stores/chat';
import { ScriptReviewView } from './ScriptReviewView';
import { SkillChangeView } from './SkillChangeView';

/**
 * Lancement d'un script d'un skill demandé par le modèle (outil run_skill_script,
 * ChatService._confirm_tool) : chaque lancement attend cet accord, sans « toujours ».
 * Le script tourne sur ce PC avec les droits de l'utilisateur, d'où l'avertissement ;
 * les fichiers du skill sont comparés à ceux qu'il a validés (ScriptReviewView) : le
 * code à lire s'il n'a rien validé, ce qui a changé depuis sinon. Échap ou fermeture
 * valent un refus ; pour un message du téléphone, il peut aussi répondre, la première
 * réponse l'emporte.
 */
export function ConfirmSkillScriptDialog() {
  const t = useT();
  const confirm = useChat((state) => state.confirm);
  if (!confirm || confirm.kind !== 'run_skill_script') return null;
  const answer = (accepted: boolean) => void answerConfirm(confirm.confirm_id, accepted);
  const raw = confirm.arguments.args;
  const args = Array.isArray(raw) ? raw.map(String) : [];
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) answer(false);
      }}
      title={t('chat.confirmScript.title', { script: confirm.tool })}
      width={confirm.review ? 680 : 560}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)} autoFocus>
            {t('chat.confirmTool.deny')}
          </Button>
          <Button variant="primary" onClick={() => answer(true)}>
            {t('chat.confirmScript.run')}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="flex items-start gap-2 text-sm text-warning" role="alert">
          <TriangleAlert size={15} className="mt-0.5 shrink-0" />
          {t('chat.confirmScript.description', { name: confirm.name })}
        </p>
        <div className="rounded-md border border-line bg-bg px-3 py-2">
          <div className="flex items-center gap-2 font-medium text-fg">
            <SquareTerminal size={14} className="shrink-0 text-accent" />
            <span className="min-w-0 truncate font-mono text-sm" dir="ltr">
              {confirm.tool}
            </span>
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-xs text-fg-2">
            <Puzzle size={12} className="shrink-0" />
            <span className="min-w-0 truncate font-mono">{confirm.name}</span>
          </div>
        </div>
        {args.length ? (
          <div>
            <p className="mb-1 text-xs text-fg-3">{t('chat.confirmScript.arguments')}</p>
            <pre
              dir="ltr"
              className="max-h-40 overflow-auto rounded-md border border-line bg-bg-3 px-2.5 py-2 font-mono text-xs break-all whitespace-pre-wrap text-fg"
            >
              {args.join(' ')}
            </pre>
          </div>
        ) : null}
        {confirm.review ? <ScriptReviewView review={confirm.review} /> : null}
        {confirm.source === 'mobile' ? (
          <p className="text-xs text-fg-3">{t('chat.confirmTool.fromPhone')}</p>
        ) : null}
      </div>
    </Dialog>
  );
}

/**
 * Modification d'un skill demandée par le modèle (outil update_skill,
 * ChatService._confirm_tool) : ce qui change (SkillChangeView), calculé sur le skill
 * tel qu'il est, avant que rien ne soit écrit. Chaque modification attend cet accord,
 * sans « toujours » ; la version d'avant est gardée (panneau Skills). Échap ou
 * fermeture valent un refus ; pour un message du téléphone, il peut aussi répondre,
 * la première réponse l'emporte.
 */
export function ConfirmUpdateSkillDialog() {
  const t = useT();
  const confirm = useChat((state) => state.confirm);
  if (!confirm || confirm.kind !== 'update_skill') return null;
  const answer = (accepted: boolean) => void answerConfirm(confirm.confirm_id, accepted);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) answer(false);
      }}
      title={t('chat.confirmUpdate.title', { name: confirm.name })}
      description={t('chat.confirmUpdate.description')}
      width={640}
      footer={
        <>
          <Button variant="secondary" onClick={() => answer(false)} autoFocus>
            {t('chat.confirmTool.deny')}
          </Button>
          <Button variant="primary" onClick={() => answer(true)}>
            {t('chat.confirmUpdate.apply')}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <SkillChangeView preview={confirm.preview} />
        {confirm.source === 'mobile' ? (
          <p className="text-xs text-fg-3">{t('chat.confirmTool.fromPhone')}</p>
        ) : null}
      </div>
    </Dialog>
  );
}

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
