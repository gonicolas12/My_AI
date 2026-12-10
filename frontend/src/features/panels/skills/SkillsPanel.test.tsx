import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TooltipProvider } from '../../../components/ui/Tooltip';
import type { SkillSummary, SkillView } from '../../../lib/api';
import type { ScriptReview } from '../../../lib/events';
import { closeAttachmentPreview, useAttachmentPreview } from '../../../stores/attachmentPreview';
import { usePanels } from '../../../stores/panels';
import { applySkillsChanged, showSkill, useSkills } from '../../../stores/skills';
import { skillName } from './skillName';
import SkillsPanel from './SkillsPanel';

const api = vi.hoisted(() => ({
  skills: vi.fn(),
  skill: vi.fn(),
  createSkill: vi.fn(),
  updateSkill: vi.fn(),
  setSkillEnabled: vi.fn(),
  deleteSkill: vi.fn(),
  importSkills: vi.fn(),
  uploadSkill: vi.fn(),
  exportSkill: vi.fn(),
  exportSkills: vi.fn(),
  addSkillFiles: vi.fn(),
  uploadSkillFile: vi.fn(),
  removeSkillFiles: vi.fn(),
  restoreSkill: vi.fn(),
  approveSkillScripts: vi.fn(),
}));
vi.mock('../../../lib/api', () => ({
  api,
  ApiError: class ApiError extends Error {},
}));

const shell = vi.hoisted(() => ({
  isDesktop: vi.fn(() => false),
  canPickFiles: vi.fn(() => false),
  pickFiles: vi.fn(),
  saveFile: vi.fn(),
}));
vi.mock('../../../lib/shell', () => ({ shell }));

const notify = vi.hoisted(() => vi.fn());
vi.mock('../../../stores/app', () => ({ notify }));

const MAIL: SkillSummary = {
  id: 'id-mail',
  name: 'redaction-mail',
  description: 'Rédige des e-mails professionnels.',
  enabled: true,
  created: '2026-12-04T09:00:00',
  updated: '2026-12-04T09:00:00',
  origin: 'chat',
  file_count: 2,
};
const REVIEW: SkillSummary = {
  ...MAIL,
  id: 'id-revue',
  name: 'revue-code',
  description: 'Relit du code.',
  enabled: false,
  origin: 'import',
  file_count: 0,
};

const view = (skill: SkillSummary, extra: Partial<SkillView> = {}): SkillView => ({
  ...skill,
  instructions: '# Étapes\n\n- Saluer\n- Conclure',
  meta: { license: 'MIT' },
  files: [
    { path: 'modeles/relance.md', size: 2048 },
    { path: 'tarifs.csv', size: 512 },
  ],
  folder: `C:\\My_AI\\data\\skills\\${skill.name}`,
  ...extra,
});

// Skill qui a un script : ses fichiers comparés à ceux que l'utilisateur a validés
const scripts = (status: ScriptReview['status'], approved: string | null = null): ScriptReview => ({
  skill: MAIL.name,
  script: null,
  status,
  approved,
  removed: status === 'changed' ? ['scripts/vieux.py'] : [],
  files: [
    {
      path: 'scripts/envoyer.py',
      size: 900,
      sha256: 'e'.repeat(64),
      script: true,
      state: status === 'changed' ? 'modified' : 'same',
      binary: false,
    },
    {
      path: 'tarifs.csv',
      size: 512,
      sha256: 'f'.repeat(64),
      script: false,
      state: 'same',
      binary: false,
    },
  ],
});
const withScript = (status: ScriptReview['status'], approved: string | null = null) =>
  view(MAIL, {
    files: [
      { path: 'scripts/envoyer.py', size: 900 },
      { path: 'tarifs.csv', size: 512 },
    ],
    scripts: scripts(status, approved),
  });

function renderPanel() {
  usePanels.setState({ open: 'skills' });
  return render(
    <TooltipProvider>
      <SkillsPanel />
    </TooltipProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  useSkills.setState({ revision: 0, focus: null });
  api.skills.mockResolvedValue({ skills: [MAIL, REVIEW] });
  api.skill.mockImplementation((id: string) =>
    Promise.resolve(view(id === MAIL.id ? MAIL : REVIEW)),
  );
  api.setSkillEnabled.mockImplementation((id: string, enabled: boolean) =>
    Promise.resolve({ ...MAIL, id, enabled }),
  );
  api.importSkills.mockResolvedValue({ imported: [MAIL], failed: [], conflict: [] });
  api.uploadSkill.mockImplementation((_file: Blob, name: string) =>
    Promise.resolve({ path: `C:/temp/${name}` }),
  );
});

describe('panneau Skills', () => {
  it('liste les skills, désactivés compris', async () => {
    renderPanel();
    expect(await screen.findByText('redaction-mail')).toBeInTheDocument();
    expect(screen.getByText('revue-code')).toBeInTheDocument();
    expect(screen.getByText('Désactivé')).toBeInTheDocument();
    expect(screen.getByText('2 fichiers')).toBeInTheDocument();
    expect(
      screen.getByRole('switch', { name: 'Proposer « redaction-mail » à My_AI' }),
    ).toBeChecked();
  });

  it('active ou désactive un skill', async () => {
    const user = userEvent.setup();
    renderPanel();
    const toggle = await screen.findByRole('switch', { name: 'Proposer « revue-code » à My_AI' });
    await user.click(toggle);
    expect(api.setSkillEnabled).toHaveBeenCalledWith('id-revue', true);
    expect(toggle).toBeChecked();
  });

  it('ouvre un skill dans son volet : instructions, fichiers, autres champs', async () => {
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByText('Rédige des e-mails professionnels.'));
    const pane = await screen.findByRole('region', { name: 'redaction-mail' });
    expect(within(pane).getByText('Étapes')).toBeInTheDocument();
    expect(within(pane).getByText('modeles/relance.md')).toBeInTheDocument();
    expect(within(pane).getByText('MIT')).toBeInTheDocument();
    expect(within(pane).getByText(/Créé dans le chat/)).toBeInTheDocument();
    expect(within(pane).getByText(/« \/redaction-mail »/)).toBeInTheDocument();
  });

  it('remet la version d’avant une modification de My_AI, puis propose de revenir', async () => {
    const user = userEvent.setup();
    const saved = new Date(Date.now() - 5 * 60_000).toISOString();
    api.skill.mockResolvedValue(
      view(MAIL, {
        previous: { name: MAIL.name, description: MAIL.description, saved, by: 'chat' },
      }),
    );
    const restored = view(MAIL, {
      instructions: '# Avant',
      previous: { name: MAIL.name, description: MAIL.description, saved, by: 'restore' },
    });
    api.restoreSkill.mockImplementation(() => {
      // Relu ensuite (skills.changed) : le skill remis
      api.skill.mockResolvedValue(restored);
      return Promise.resolve(restored);
    });
    renderPanel();
    await user.click(await screen.findByText('Rédige des e-mails professionnels.'));
    const pane = await screen.findByRole('region', { name: 'redaction-mail' });
    expect(
      within(pane).getByText(
        /^Version d'avant la dernière modification de My_AI \(il y a 5 minutes\)$/,
      ),
    ).toBeInTheDocument();
    await user.click(within(pane).getByRole('button', { name: 'Revenir à cette version' }));
    expect(api.restoreSkill).toHaveBeenCalledWith('id-mail');
    expect(await within(pane).findByText('Avant')).toBeInTheDocument();
    expect(within(pane).getByText(/Version d'avant votre retour en arrière/)).toBeInTheDocument();
  });

  it('dit où en est la validation des scripts, et les valide tels qu’ils sont montrés', async () => {
    const user = userEvent.setup();
    const saved = new Date(Date.now() - 5 * 60_000).toISOString();
    api.skill.mockResolvedValue(withScript('changed', saved));
    api.approveSkillScripts.mockImplementation(() => {
      const approved = withScript('approved', new Date().toISOString());
      api.skill.mockResolvedValue(approved);
      return Promise.resolve(approved);
    });
    renderPanel();
    await user.click(await screen.findByText('Rédige des e-mails professionnels.'));
    const pane = await screen.findByRole('region', { name: 'redaction-mail' });
    expect(
      within(pane).getByText(
        /Des fichiers ont changé depuis votre validation \(il y a 5 minutes\)/,
      ),
    ).toBeInTheDocument();
    expect(within(pane).getByText('scripts/vieux.py')).toBeInTheDocument();
    expect(within(pane).getByText('modifié')).toBeInTheDocument();
    expect(within(pane).getByTitle(`Empreinte SHA-256 : ${'e'.repeat(64)}`)).toBeInTheDocument();
    await user.click(within(pane).getByRole('button', { name: 'Valider ces fichiers' }));
    expect(api.approveSkillScripts).toHaveBeenCalledWith('id-mail', {
      'scripts/envoyer.py': 'e'.repeat(64),
      'tarifs.csv': 'f'.repeat(64),
    });
    expect(
      await within(pane).findByText(/Fichiers validés \(.+\) et inchangés/),
    ).toBeInTheDocument();
    expect(within(pane).queryByRole('button', { name: 'Valider ces fichiers' })).toBeNull();
  });

  it('montre les scripts d’un skill importé, avec leurs empreintes, avant tout lancement', async () => {
    const user = userEvent.setup();
    shell.canPickFiles.mockReturnValue(true);
    shell.pickFiles.mockResolvedValue(['C:/Users/moi/mail.skill']);
    api.skill.mockResolvedValue(withScript('new'));
    api.approveSkillScripts.mockResolvedValue(withScript('approved', new Date().toISOString()));
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Importer/ }));
    const screenOfScripts = await screen.findByRole('dialog', {
      name: 'Scripts du skill « redaction-mail »',
    });
    expect(
      within(screenOfScripts).getByText(/Ce skill apporte des scripts, que My_AI lance/),
    ).toBeInTheDocument();
    expect(within(screenOfScripts).queryByText(/Rien n'est encore validé/)).toBeNull();
    // Un clic sur un script l'ouvre dans la fenêtre d'aperçu
    await user.click(within(screenOfScripts).getByText('scripts/envoyer.py'));
    const preview = useAttachmentPreview.getState();
    expect(preview.open).toBe(true);
    expect(preview.items[preview.index]).toMatchObject({
      kind: 'document',
      title: 'scripts/envoyer.py',
    });
    act(() => closeAttachmentPreview());
    await user.click(within(screenOfScripts).getByRole('button', { name: 'Valider ces fichiers' }));
    expect(api.approveSkillScripts).toHaveBeenCalledWith('id-mail', {
      'scripts/envoyer.py': 'e'.repeat(64),
      'tarifs.csv': 'f'.repeat(64),
    });
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: /Scripts du skill/ })).toBeNull(),
    );
    shell.canPickFiles.mockReturnValue(false);
  });

  it('« Plus tard » referme l’écran des scripts sans rien valider', async () => {
    const user = userEvent.setup();
    shell.canPickFiles.mockReturnValue(true);
    shell.pickFiles.mockResolvedValue(['C:/Users/moi/mail.skill']);
    api.skill.mockResolvedValue(withScript('new'));
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Importer/ }));
    await user.click(await screen.findByRole('button', { name: 'Plus tard' }));
    expect(screen.queryByRole('dialog', { name: /Scripts du skill/ })).toBeNull();
    expect(api.approveSkillScripts).not.toHaveBeenCalled();
    shell.canPickFiles.mockReturnValue(false);
  });

  it('ouvre l’aperçu d’un fichier du skill au clic, ses voisins à côté', async () => {
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByText('Rédige des e-mails professionnels.'));
    const pane = await screen.findByRole('region', { name: 'redaction-mail' });
    await user.click(within(pane).getByRole('button', { name: /tarifs\.csv/ }));
    const preview = useAttachmentPreview.getState();
    expect(preview.open).toBe(true);
    expect(preview.index).toBe(1);
    expect(
      preview.items.map((item) => (item.kind === 'document' ? `${item.path} | ${item.title}` : '')),
    ).toEqual([
      'C:\\My_AI\\data\\skills\\redaction-mail\\modeles\\relance.md | modeles/relance.md',
      'C:\\My_AI\\data\\skills\\redaction-mail\\tarifs.csv | tarifs.csv',
    ]);
    closeAttachmentPreview();
  });

  it('joint des fichiers à un nouveau skill, à l’enregistrement', async () => {
    const user = userEvent.setup();
    const created = view({ ...MAIL, id: 'id-neuf', name: 'fiche' }, { files: [] });
    api.createSkill.mockResolvedValue(created);
    api.uploadSkillFile.mockImplementation((_id: string, _file: Blob, name: string) =>
      Promise.resolve({ ...created, files: [{ path: name, size: 3 }] }),
    );
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Nouveau skill/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Nouveau skill' });
    expect(within(dialog).getByText(/Aucun fichier/)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/^Nom/), 'fiche');
    await user.type(within(dialog).getByLabelText(/^Description/), 'Fiche produit.');
    await user.type(within(dialog).getByLabelText(/^Instructions/), '- Lis catalogue.csv');
    await user.upload(within(dialog).getByTestId('skill-files-input'), [
      new File(['a,b'], 'catalogue.csv'),
      new File(['x'], 'regles.md'),
    ]);
    expect(within(dialog).getByText('catalogue.csv')).toBeInTheDocument();
    // Un fichier joint par erreur se retire avant l'enregistrement
    await user.click(within(dialog).getByRole('button', { name: 'Ne pas joindre « regles.md »' }));
    expect(within(dialog).queryByText('regles.md')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() => expect(api.uploadSkillFile).toHaveBeenCalledTimes(1));
    expect(api.uploadSkillFile).toHaveBeenCalledWith('id-neuf', expect.any(File), 'catalogue.csv');
    expect(api.createSkill).toHaveBeenCalledBefore(api.uploadSkillFile);
    await waitFor(() => expect(api.skill).toHaveBeenCalledWith('id-neuf'));
  });

  it('joint au skill les fichiers glissés sur le formulaire, sans les importer', async () => {
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Nouveau skill/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Nouveau skill' });
    const section = within(dialog).getByRole('region', { name: 'Fichiers' });
    const file = new File(['a,b'], 'catalogue.csv');
    const transfer = {
      types: ['Files'],
      files: [file],
      items: [{ kind: 'file', webkitGetAsEntry: (): unknown => null, getAsFile: () => file }],
      dropEffect: 'none',
    };
    fireEvent.dragOver(section, { dataTransfer: transfer });
    fireEvent.drop(section, { dataTransfer: transfer });
    expect(await within(dialog).findByText('catalogue.csv')).toBeInTheDocument();
    expect(within(dialog).getByText('nouveau')).toBeInTheDocument();
    // Le panneau, derrière, n'importe rien
    expect(api.uploadSkill).not.toHaveBeenCalled();
    expect(api.importSkills).not.toHaveBeenCalled();
  });

  it('retire et ajoute des fichiers d’un skill existant (dialogue du système)', async () => {
    const user = userEvent.setup();
    shell.canPickFiles.mockReturnValue(true);
    shell.pickFiles.mockResolvedValue(['C:\\Users\\moi\\references', 'C:\\Users\\moi\\tarifs.csv']);
    api.updateSkill.mockImplementation((id: string) =>
      Promise.resolve(view(id === MAIL.id ? MAIL : REVIEW)),
    );
    api.removeSkillFiles.mockResolvedValue(view(MAIL));
    api.addSkillFiles.mockResolvedValue(view(MAIL));
    renderPanel();
    await screen.findByText('redaction-mail');
    const row = screen.getByText('redaction-mail').closest('li')!;
    await user.click(within(row).getByRole('button', { name: 'Modifier' }));
    const dialog = await screen.findByRole('dialog', { name: 'Modifier le skill' });
    await user.click(
      within(dialog).getByRole('button', { name: 'Retirer « modeles/relance.md »' }),
    );
    expect(within(dialog).getByText('retiré à l’enregistrement'.replace('’', "'"))).toBeVisible();
    await user.click(within(dialog).getByRole('button', { name: /Joindre des fichiers/ }));
    expect(shell.pickFiles).toHaveBeenCalledWith('All');
    // Même nom qu'un fichier du skill : il le remplace
    expect(await within(dialog).findByText('remplace l’actuel'.replace('’', "'"))).toBeVisible();
    expect(within(dialog).getByText('references')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    await waitFor(() =>
      expect(api.addSkillFiles).toHaveBeenCalledWith(MAIL.id, [
        'C:\\Users\\moi\\references',
        'C:\\Users\\moi\\tarifs.csv',
      ]),
    );
    expect(api.removeSkillFiles).toHaveBeenCalledWith(MAIL.id, ['modeles/relance.md']);
    expect(api.removeSkillFiles).toHaveBeenCalledBefore(api.addSkillFiles);
    shell.canPickFiles.mockReturnValue(false);
  });

  it('crée un skill à la main, nom normalisé sous le champ', async () => {
    const user = userEvent.setup();
    const created = view({ ...MAIL, id: 'id-neuf', name: 'relecture-contrat' });
    api.createSkill.mockResolvedValue(created);
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Nouveau skill/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Nouveau skill' });
    await user.type(within(dialog).getByLabelText(/^Nom/), 'Relecture Contrat');
    expect(within(dialog).getByText('Enregistré sous « relecture-contrat »')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    // Description et instructions manquantes : refusé avant le serveur
    expect(within(dialog).getByRole('alert')).toHaveTextContent('La description est obligatoire');
    await user.type(within(dialog).getByLabelText(/^Description/), 'Relit un contrat.');
    await user.type(within(dialog).getByLabelText(/^Instructions/), '- Lire tout');
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));
    expect(api.createSkill).toHaveBeenCalledWith({
      name: 'Relecture Contrat',
      description: 'Relit un contrat.',
      instructions: '- Lire tout',
    });
    await waitFor(() => expect(api.skill).toHaveBeenCalledWith('id-neuf'));
  });

  it('importe des fichiers choisis dans le navigateur, et demande avant de remplacer', async () => {
    const user = userEvent.setup();
    api.importSkills
      .mockResolvedValueOnce({
        imported: [],
        failed: [],
        conflict: ['redaction-mail'],
        message: 'x',
      })
      .mockResolvedValueOnce({
        imported: [MAIL],
        failed: [{ source: 'casse.zip', error: '« casse.zip » illisible' }],
        conflict: [],
      });
    renderPanel();
    await screen.findByText('redaction-mail');
    const input = screen.getByTestId('skills-file-input');
    await user.upload(input, [
      new File(['---\nname: redaction-mail\n---'], 'SKILL.md'),
      new File(['zip'], 'casse.zip'),
    ]);
    expect(api.uploadSkill).toHaveBeenCalledTimes(2);
    expect(api.importSkills).toHaveBeenCalledWith(['C:/temp/SKILL.md', 'C:/temp/casse.zip'], 'ask');
    const question = await screen.findByRole('dialog', { name: 'Skills déjà présents' });
    expect(question).toHaveTextContent('Un skill s’appelle déjà redaction-mail'.replace('’', "'"));
    await user.click(within(question).getByRole('button', { name: 'Garder les deux' }));
    expect(api.importSkills).toHaveBeenLastCalledWith(
      ['C:/temp/SKILL.md', 'C:/temp/casse.zip'],
      'keep',
    );
    await waitFor(() => expect(notify).toHaveBeenCalledWith('error', '« casse.zip » illisible'));
  });

  it('importe par le dialogue du système dans la fenêtre de l’appli', async () => {
    const user = userEvent.setup();
    shell.canPickFiles.mockReturnValue(true);
    shell.pickFiles.mockResolvedValue(['C:/Users/moi/pdf.skill']);
    renderPanel();
    await user.click(await screen.findByRole('button', { name: /Importer/ }));
    expect(shell.pickFiles).toHaveBeenCalledWith('Skill');
    await waitFor(() =>
      expect(api.importSkills).toHaveBeenCalledWith(['C:/Users/moi/pdf.skill'], 'ask'),
    );
    shell.canPickFiles.mockReturnValue(false);
  });

  it('supprime un skill après confirmation', async () => {
    const user = userEvent.setup();
    api.deleteSkill.mockResolvedValue({ ok: true });
    renderPanel();
    await screen.findByText('redaction-mail');
    const row = screen.getByText('redaction-mail').closest('li')!;
    await user.click(within(row).getByRole('button', { name: 'Supprimer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Supprimer le skill' });
    expect(dialog).toHaveTextContent('Supprimer « redaction-mail » et ses fichiers');
    await user.click(within(dialog).getByRole('button', { name: 'Supprimer' }));
    expect(api.deleteSkill).toHaveBeenCalledWith('id-mail');
  });

  it('s’ouvre sur le skill d’une carte de réponse', async () => {
    showSkill('id-revue', 'revue-code');
    expect(usePanels.getState().open).toBe('skills');
    renderPanel();
    expect(await screen.findByRole('region', { name: 'revue-code' })).toBeInTheDocument();
    expect(api.skill).toHaveBeenCalledWith('id-revue');
    expect(useSkills.getState().focus).toBeNull();
  });

  it('signale le skill d’une carte qui n’existe plus', async () => {
    showSkill('id-parti', 'ancien-skill');
    api.skill.mockRejectedValue(new Error('absent'));
    renderPanel();
    await waitFor(() =>
      expect(notify).toHaveBeenCalledWith(
        'warning',
        'Ce skill n’existe plus : « ancien-skill ».'.replace('’', "'"),
      ),
    );
  });

  it('se relit quand un skill change ailleurs (chat, conversation Code)', async () => {
    renderPanel();
    await screen.findByText('redaction-mail');
    api.skills.mockResolvedValue({ skills: [MAIL] });
    act(() => applySkillsChanged());
    await waitFor(() => expect(screen.queryByText('revue-code')).toBeNull());
  });
});

describe('nom d’un skill', () => {
  it('suit la norme comme le serveur', () => {
    expect(skillName('Rédaction de mails PRO')).toBe('redaction-de-mails-pro');
    expect(skillName('  --code__review--  ')).toBe('code-review');
    expect(skillName('メール作成')).toBe('メール作成');
    expect(skillName('ガイド')).toBe('ガイド');
    expect(skillName('написание писем')).toBe('написание-писем');
    expect(skillName('x'.repeat(80))).toBe('x'.repeat(64));
  });
});
