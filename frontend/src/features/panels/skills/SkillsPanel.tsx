/*
 * Skills : savoir-faire réutilisables que My_AI suit quand une demande y
 * correspond (core/skills.py), au format SKILL.md de la norme ouverte Agent
 * Skills.
 *
 * Le panneau les liste (activé ou non), les crée et les modifie à la main, les
 * importe (.md, .zip, .skill, dossier : bouton Importer ou fichiers glissés sur
 * le panneau) et les exporte. Un clic sur un skill ouvre son volet, à droite ;
 * la carte d'une réponse qui a créé ou modifié un skill ouvre le panneau sur
 * lui (stores/skills.ts). Ce que le chat ou la conversation Code y changent
 * paraît aussitôt (skills.changed).
 *
 * Un skill importé qui apporte des scripts ouvre l'écran de leurs fichiers, chacun
 * avec son empreinte : les valider ici retient ces empreintes ; un fichier modifié
 * ensuite sera remontré avant de tourner (core/skill_scripts.py).
 */

import {
  Download,
  LoaderCircle,
  Pencil,
  Plus,
  Puzzle,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
} from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Button, IconButton } from '../../../components/ui/Button';
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog';
import { Dialog } from '../../../components/ui/Dialog';
import { Switch } from '../../../components/ui/Switch';
import { useT } from '../../../i18n';
import { api, type SkillConflictChoice, type SkillSummary, type SkillView } from '../../../lib/api';
import { cn } from '../../../lib/cn';
import { shell } from '../../../lib/shell';
import { notify } from '../../../stores/app';
import { openAttachmentPreview } from '../../../stores/attachmentPreview';
import { closePanel } from '../../../stores/panels';
import { motionMs, PANE_MS } from '../../../stores/preview';
import { clearSkillFocus, type SkillFocus, useSkills } from '../../../stores/skills';
import { ScriptFileList, ScriptReviewStatus } from '../../chat/ScriptReviewView';
import { type DropTarget, useFileDrop } from '../../chat/useFileDrop';
import { PanelDialog } from '../PanelDialog';
import { SkillDetail } from './SkillDetail';
import { skillFiles } from './skillFiles';
import { SkillForm } from './SkillForm';
import {
  errorText,
  exportAllSkills,
  IMPORT_ACCEPT,
  reportFailures,
  uploadSkillFiles,
} from './transfer';

const Notice = ({ children }: { children: ReactNode }) => (
  <p className="flex items-center gap-2 px-1 py-2 text-sm text-fg-2">{children}</p>
);

/** Import en attente d'une réponse : des skills portent déjà ces noms */
interface Conflict {
  paths: string[];
  names: string[];
}

function Row({
  skill,
  selected,
  onOpen,
  onToggle,
  onEdit,
  onDelete,
}: {
  skill: SkillSummary;
  selected: boolean;
  onOpen: () => void;
  onToggle: (enabled: boolean) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const t = useT();
  return (
    <li
      className={cn(
        'flex items-start gap-3 rounded-md border px-3.5 py-3 transition-colors duration-150',
        selected ? 'border-accent bg-accent-soft' : 'border-line bg-bg hover:bg-hover',
      )}
    >
      <Puzzle
        size={16}
        aria-hidden
        className={cn('mt-0.5 shrink-0', skill.enabled ? 'text-accent' : 'text-fg-3')}
      />
      <button
        type="button"
        onClick={onOpen}
        aria-current={selected ? 'true' : undefined}
        className="min-w-0 flex-1 text-start"
      >
        <span className="flex min-w-0 items-baseline gap-2">
          <span
            className={cn(
              'truncate font-mono text-sm font-semibold',
              skill.enabled ? 'text-fg' : 'text-fg-3',
            )}
          >
            {skill.name}
          </span>
          {!skill.enabled ? (
            <span className="shrink-0 rounded-sm bg-bg-3 px-1 text-2xs font-medium text-fg-2">
              {t('skills.disabled')}
            </span>
          ) : null}
          {skill.file_count ? (
            <span className="shrink-0 text-2xs text-fg-3">
              {t('skills.files', { count: skill.file_count })}
            </span>
          ) : null}
        </span>
        <span className="mt-0.5 line-clamp-2 block text-sm text-fg-2">{skill.description}</span>
      </button>
      <div className="flex shrink-0 items-center gap-1">
        <Switch
          checked={skill.enabled}
          onCheckedChange={onToggle}
          label={t('skills.enable', { name: skill.name })}
        />
        <IconButton label={t('common.edit')} size="sm" onClick={onEdit}>
          <Pencil size={14} />
        </IconButton>
        <IconButton
          label={t('common.delete')}
          size="sm"
          onClick={onDelete}
          className="hover:text-error!"
        >
          <Trash2 size={14} />
        </IconButton>
      </div>
    </li>
  );
}

export default function SkillsPanel() {
  const t = useT();
  const revision = useSkills((state) => state.revision);
  const [skills, setSkills] = useState<SkillSummary[] | null>(null);
  const [failed, setFailed] = useState('');
  const [tick, setTick] = useState(0);
  // Carte d'une réponse cliquée : le panneau s'ouvre sur ce skill ; une fois la
  // liste lue, un skill disparu depuis est cherché par son nom, sinon signalé
  const pendingFocus = useRef<SkillFocus | null>(useSkills.getState().focus);
  // Skill dont le volet est ouvert, et son contenu
  const [selected, setSelected] = useState<string | null>(
    () => useSkills.getState().focus?.id ?? null,
  );
  const [detail, setDetail] = useState<SkillView | null>(null);
  const [detailError, setDetailError] = useState('');
  const [closing, setClosing] = useState(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [editing, setEditing] = useState<SkillView | 'new' | null>(null);
  const [deleting, setDeleting] = useState<SkillSummary | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [importing, setImporting] = useState(false);
  // Skills importés dont les scripts attendent d'être validés : un écran chacun
  const [reviews, setReviews] = useState<SkillView[]>([]);
  const [approving, setApproving] = useState(false);
  const [glow, setGlow] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const reload = () => setTick((value) => value + 1);

  // Le skill à montrer est pris : la prochaine ouverture repart de la liste
  useEffect(() => {
    clearSkillFocus();
  }, []);

  // Liste, relue à chaque changement venu du serveur (chat, conversation Code, import)
  useEffect(() => {
    let alive = true;
    api.skills().then(
      ({ skills: list }) => {
        if (!alive) return;
        setSkills(list);
        setFailed('');
        const focus = pendingFocus.current;
        pendingFocus.current = null;
        if (focus && !list.some((skill) => skill.id === focus.id)) {
          const renamed = list.find((skill) => skill.name === focus.name);
          setSelected(renamed ? renamed.id : null);
          if (!renamed) notify('warning', t('skills.notFound', { name: focus.name }));
        }
      },
      (error: unknown) => {
        if (alive) setFailed(errorText(error));
      },
    );
    return () => {
      alive = false;
    };
  }, [tick, revision, t]);

  // Volet du skill choisi : son contenu, relu aussi à chaque changement
  useEffect(() => {
    if (!selected) return undefined;
    let alive = true;
    api.skill(selected).then(
      (view) => {
        if (!alive) return;
        setDetail(view);
        setDetailError('');
      },
      (error: unknown) => {
        if (!alive) return;
        setDetail(null);
        setDetailError(errorText(error));
      },
    );
    return () => {
      alive = false;
    };
  }, [selected, tick, revision]);

  /** Ouvre le volet d'un skill (un autre déjà ouvert : le volet passe à lui) */
  const open = useCallback((id: string) => {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    closeTimer.current = null;
    setClosing(false);
    setDetail((current) => (current?.id === id ? current : null));
    setDetailError('');
    setSelected(id);
  }, []);

  /** Referme le volet : il se replie, puis disparaît */
  const closeDetail = () => {
    if (!selected || closeTimer.current) return;
    const delay = motionMs(PANE_MS);
    if (!delay) {
      setSelected(null);
      setDetail(null);
      return;
    }
    setClosing(true);
    closeTimer.current = setTimeout(() => {
      closeTimer.current = null;
      setClosing(false);
      setSelected(null);
      setDetail(null);
    }, delay);
  };

  useEffect(
    () => () => {
      if (closeTimer.current) clearTimeout(closeTimer.current);
    },
    [],
  );

  // ── Import ──────────────────────────────────────────────────────────────

  const importPaths = useCallback(
    async (paths: string[], choice: SkillConflictChoice = 'ask') => {
      if (!paths.length) return;
      setImporting(true);
      try {
        const result = await api.importSkills(paths, choice);
        if (result.conflict.length) {
          setConflict({ paths, names: result.conflict });
          return;
        }
        reportFailures(result);
        reload();
        const first = result.imported[0];
        if (first) open(first.id);
        // Des scripts arrivés avec l'import : leur écran, avant tout lancement
        const views = await Promise.all(
          result.imported.map((skill) => api.skill(skill.id).catch(() => null)),
        );
        setReviews(
          views.filter(
            (view): view is SkillView => !!view?.scripts && view.scripts.status !== 'approved',
          ),
        );
      } catch (error) {
        notify('error', errorText(error));
      } finally {
        setImporting(false);
      }
    },
    [open],
  );

  const importFiles = useCallback(
    async (files: File[]) => {
      if (!files.length) return;
      setImporting(true);
      const paths = await uploadSkillFiles(files);
      setImporting(false);
      await importPaths(paths);
    },
    [importPaths],
  );

  // Fichiers ou dossiers glissés sur le panneau (ou sur le voile autour) : par leur
  // chemin dans la fenêtre de l'appli, par leur contenu dans un navigateur
  const dropTarget = useMemo<DropTarget>(
    () => ({
      onPaths: (paths) => void importPaths(paths),
      onFiles: (files) => void importFiles(files),
      setDropping: setGlow,
    }),
    [importPaths, importFiles],
  );
  const drop = useFileDrop('skills', dropTarget);

  const chooseFiles = async () => {
    if (!shell.canPickFiles()) {
      fileInput.current?.click();
      return;
    }
    const paths = await shell.pickFiles('Skill');
    await importPaths(paths);
  };

  // ── Autres actions ───────────────────────────────────────────────────────

  const toggle = async (skill: SkillSummary, enabled: boolean) => {
    // Tout de suite à l'écran ; relu de toute façon (skills.changed)
    setSkills((list) =>
      list ? list.map((item) => (item.id === skill.id ? { ...item, enabled } : item)) : list,
    );
    try {
      await api.setSkillEnabled(skill.id, enabled);
    } catch (error) {
      notify('error', errorText(error));
      reload();
    }
  };

  const edit = async (skill: SkillSummary) => {
    try {
      setEditing(detail?.id === skill.id ? detail : await api.skill(skill.id));
    } catch (error) {
      notify('error', errorText(error));
    }
  };

  // Version d'avant la dernière modification du modèle remise : le volet se relit
  // (skills.changed), la version qu'elle remplace y est proposée à son tour
  const [restoring, setRestoring] = useState(false);
  const restore = async (skill: SkillView) => {
    setRestoring(true);
    try {
      setDetail(await api.restoreSkill(skill.id));
      reload();
    } catch (error) {
      notify('error', errorText(error));
    } finally {
      setRestoring(false);
    }
  };

  // Fichiers d'un skill validés tels qu'ils sont montrés (volet, écran d'import) :
  // changés depuis, le serveur refuse et le skill est relu
  const approveScripts = async (skill: SkillView): Promise<boolean> => {
    if (!skill.scripts) return false;
    setApproving(true);
    try {
      const files = Object.fromEntries(skill.scripts.files.map((file) => [file.path, file.sha256]));
      const view = await api.approveSkillScripts(skill.id, files);
      if (selected === skill.id) setDetail(view);
      return true;
    } catch (error) {
      notify('error', errorText(error));
      reload();
      return false;
    } finally {
      setApproving(false);
    }
  };

  const reviewing = reviews[0] ?? null;
  const nextReview = () => setReviews((list) => list.slice(1));
  const approveReviewed = async () => {
    if (!reviewing) return;
    if (await approveScripts(reviewing)) {
      nextReview();
      return;
    }
    // Changés pendant la lecture : l'écran montre les fichiers tels qu'ils sont
    const fresh = await api.skill(reviewing.id).catch(() => null);
    setReviews((list) => (fresh?.scripts ? [fresh, ...list.slice(1)] : list.slice(1)));
  };

  const remove = async (skill: SkillSummary) => {
    try {
      await api.deleteSkill(skill.id);
      if (selected === skill.id) {
        setSelected(null);
        setDetail(null);
      }
      reload();
    } catch (error) {
      notify('error', errorText(error));
    }
  };

  let body: ReactNode;
  if (failed) {
    body = <Notice>{failed}</Notice>;
  } else if (!skills) {
    body = (
      <Notice>
        <LoaderCircle size={14} className="spin text-accent" /> {t('common.loading')}
      </Notice>
    );
  } else if (!skills.length) {
    body = <Notice>{t('skills.empty')}</Notice>;
  } else {
    body = (
      <ul className="space-y-2">
        {skills.map((skill) => (
          <Row
            key={skill.id}
            skill={skill}
            selected={skill.id === selected && !closing}
            onOpen={() => open(skill.id)}
            onToggle={(enabled) => void toggle(skill, enabled)}
            onEdit={() => void edit(skill)}
            onDelete={() => setDeleting(skill)}
          />
        ))}
      </ul>
    );
  }

  const shown = selected ? skills?.find((skill) => skill.id === selected) : undefined;

  return (
    <PanelDialog
      open
      onOpenChange={(value) => {
        if (!value) closePanel();
      }}
      icon={Puzzle}
      title={t('skills.title')}
      description={t('skills.description')}
      width={820}
      flush
      // Formulaire ouvert : ce qu'on y dépose lui est joint, rien n'est importé
      dropTarget={editing ? undefined : drop}
      glow={glow && !editing}
      onEscapeKeyDown={(event) => {
        // Échap referme d'abord le volet du skill
        if (selected && !closing) {
          event.preventDefault();
          closeDetail();
        }
      }}
      aside={
        selected ? (
          <SkillDetail
            key={selected}
            skill={detail}
            error={detailError}
            onClose={closeDetail}
            onEdit={() => (detail ? setEditing(detail) : undefined)}
            onDelete={() => (shown ? setDeleting(shown) : undefined)}
            onRestore={() => (detail ? void restore(detail) : undefined)}
            restoring={restoring}
            onApproveScripts={() => (detail ? void approveScripts(detail) : undefined)}
            approving={approving}
          />
        ) : undefined
      }
      asideClosing={closing}
    >
      <div className="flex h-full flex-col">
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-5 py-3">
          <Button variant="primary" onClick={() => setEditing('new')} disabled={Boolean(failed)}>
            <Plus size={15} /> {t('skills.new')}
          </Button>
          <Button
            variant="secondary"
            onClick={() => void chooseFiles()}
            disabled={Boolean(failed) || importing}
          >
            {importing ? <LoaderCircle size={15} className="spin" /> : <Upload size={15} />}{' '}
            {t('skills.import')}
          </Button>
          <Button
            variant="secondary"
            onClick={() => void exportAllSkills()}
            disabled={!skills?.length}
          >
            <Download size={15} /> {t('skills.exportAll')}
          </Button>
          <span className="flex-1" />
          <IconButton label={t('common.refresh')} size="lg" onClick={reload}>
            <RefreshCw size={16} />
          </IconButton>
          {/* Navigateur : les fichiers choisis partent au serveur, puis s'importent */}
          <input
            ref={fileInput}
            type="file"
            multiple
            accept={IMPORT_ACCEPT}
            className="hidden"
            data-testid="skills-file-input"
            onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              event.target.value = '';
              void importFiles(files);
            }}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-3">
          {body}
          <p className="mt-3 px-1 text-xs text-fg-3">{t('skills.dropHint')}</p>
        </div>
      </div>

      {editing ? (
        <SkillForm
          skill={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            setEditing(null);
            reload();
            open(saved.id);
          }}
        />
      ) : null}

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => {
          if (!value) setDeleting(null);
        }}
        title={t('skills.delete.title')}
        message={deleting ? t('skills.delete.message', { name: deleting.name }) : ''}
        confirmLabel={t('common.delete')}
        danger
        onConfirm={() => {
          if (deleting) void remove(deleting);
        }}
      />

      <Dialog
        open={conflict !== null}
        onOpenChange={(value) => {
          if (!value) setConflict(null);
        }}
        title={t('skills.conflict.title')}
        description={
          conflict
            ? t('skills.conflict.message', {
                count: conflict.names.length,
                names: conflict.names.join(', '),
              })
            : ''
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => setConflict(null)}>
              {t('common.cancel')}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                const pending = conflict;
                setConflict(null);
                if (pending) void importPaths(pending.paths, 'keep');
              }}
            >
              {t('skills.conflict.keep')}
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                const pending = conflict;
                setConflict(null);
                if (pending) void importPaths(pending.paths, 'replace');
              }}
            >
              {t('skills.conflict.replace')}
            </Button>
          </>
        }
      />

      <Dialog
        open={reviewing !== null}
        onOpenChange={(value) => {
          if (!value) nextReview();
        }}
        title={reviewing ? t('skills.scripts.importTitle', { name: reviewing.name }) : ''}
        description={t('skills.scripts.importText')}
        width={620}
        footer={
          <>
            <Button variant="secondary" onClick={nextReview}>
              {t('skills.scripts.later')}
            </Button>
            <Button variant="primary" onClick={() => void approveReviewed()} disabled={approving}>
              {approving ? <LoaderCircle size={15} className="spin" /> : <ShieldCheck size={15} />}
              {t('skills.scripts.approve')}
            </Button>
          </>
        }
      >
        {reviewing?.scripts ? (
          <div className="space-y-2">
            {/* Rien de validé : l'explication au-dessus suffit ; un skill déjà validé
                remplacé par l'import : ce qui a changé depuis */}
            {reviewing.scripts.status === 'changed' ? (
              <ScriptReviewStatus review={reviewing.scripts} panel />
            ) : null}
            <ScriptFileList
              files={reviewing.scripts.files}
              onOpen={(path) => {
                const index = reviewing.files.findIndex((file) => file.path === path);
                if (index >= 0) openAttachmentPreview(skillFiles(reviewing), index);
              }}
            />
          </div>
        ) : null}
      </Dialog>
    </PanelDialog>
  );
}
