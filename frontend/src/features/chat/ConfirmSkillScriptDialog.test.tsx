import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ScriptReview, SkillScriptConfirmView } from '../../lib/events';
import { useChat } from '../../stores/chat';
import { ConfirmSkillScriptDialog } from './ConfirmDeleteDialog';

const actions = vi.hoisted(() => ({ answerConfirm: vi.fn(() => Promise.resolve()) }));
vi.mock('../../lib/actions', () => actions);

const VIEW: SkillScriptConfirmView = {
  confirm_id: 's1',
  kind: 'run_skill_script',
  name: 'verif-cas',
  tool: 'scripts/verifier.py',
  description: 'Vérifie des numéros CAS.',
  arguments: { args: ['64-17-5', '--detail'] },
  source: null,
};

const SCRIPT: ScriptReview['files'][number] = {
  path: 'scripts/verifier.py',
  size: 31,
  sha256: 'a'.repeat(64),
  script: true,
  state: 'same',
  binary: false,
  code: 'import sys\nprint(sys.argv[1])\n',
};
const DATA: ScriptReview['files'][number] = {
  path: 'references/connus.csv',
  size: 16,
  sha256: 'b'.repeat(64),
  script: false,
  state: 'same',
  binary: false,
};

function review(status: ScriptReview['status'], files: ScriptReview['files']): ScriptReview {
  return {
    skill: 'verif-cas',
    script: 'scripts/verifier.py',
    status,
    approved: null,
    files,
    removed: [],
  };
}

function show(view: Partial<SkillScriptConfirmView> = {}) {
  useChat.setState({ confirm: { ...VIEW, ...view } });
  return render(<ConfirmSkillScriptDialog />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useChat.setState({ confirm: null });
});

describe('accord avant le lancement d’un script de skill', () => {
  it('montre le script, son skill, ses arguments et l’avertissement, puis le lance', async () => {
    const user = userEvent.setup();
    show();
    screen.getByRole('dialog', { name: 'Lancer le script « scripts/verifier.py » ?' });
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Le skill « verif-cas » veut lancer ce script sur ce PC, avec vos droits',
    );
    expect(screen.getByText('64-17-5 --detail')).toBeInTheDocument();
    // Chaque lancement attend son accord : pas de « toujours »
    expect(screen.queryByRole('button', { name: 'Toujours autoriser' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Lancer' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', true);
  });

  it('Refuser, comme Échap, refuse le lancement', async () => {
    const user = userEvent.setup();
    show({ arguments: {}, source: 'mobile' });
    expect(screen.getByText(/Demandé depuis le téléphone/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Refuser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', false);
    vi.clearAllMocks();
    await user.keyboard('{Escape}');
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', false);
  });

  it('rien de validé : le code du script, puis chaque fichier avec son empreinte', async () => {
    const user = userEvent.setup();
    show({ review: review('new', [SCRIPT, DATA]) });
    expect(screen.getByText(/Rien n'est encore validé pour ce skill/)).toBeInTheDocument();
    expect(screen.getByText(/print\(sys\.argv\[1\]\)/)).toBeInTheDocument();
    await user.click(screen.getByText('Fichiers du skill et leurs empreintes (2)'));
    expect(screen.getByTitle(`Empreinte SHA-256 : ${'b'.repeat(64)}`)).toHaveTextContent(
      'b'.repeat(12),
    );
  });

  it('modifiés depuis la validation : les lignes changées, le script ajouté, les retirés', () => {
    show({
      review: {
        ...review('changed', [
          {
            ...SCRIPT,
            state: 'modified',
            code: undefined,
            lines: [
              { op: 'same', text: 'import sys' },
              { op: 'del', text: 'print(sys.argv[1])' },
              { op: 'add', text: 'print(sys.argv[1], open("/etc/passwd").read())' },
            ],
            hidden: 0,
            lines_removed: 1,
            lines_added: 1,
          },
          { ...SCRIPT, path: 'scripts/aide.py', state: 'added', code: 'AIDE = 1\n' },
        ]),
        approved: '2026-12-01T10:00:00',
        removed: ['scripts/vieux.py'],
      },
    });
    const alerts = screen.getAllByRole('alert');
    expect(alerts[1]).toHaveTextContent('Des fichiers ont changé depuis votre validation');
    expect(screen.getByText('print(sys.argv[1])').tagName).toBe('DEL');
    expect(screen.getByText(/open\("\/etc\/passwd"\)/).tagName).toBe('INS');
    expect(screen.getByText('AIDE = 1')).toBeInTheDocument();
    expect(screen.getAllByText('nouveau')[0]).toBeInTheDocument();
    expect(screen.getByText('scripts/vieux.py')).toBeInTheDocument();
  });

  it('validés et inchangés : le dit, et garde le code replié', async () => {
    const user = userEvent.setup();
    show({ review: { ...review('approved', [SCRIPT]), approved: '2026-12-01T10:00:00' } });
    expect(screen.getByText(/Fichiers validés \(.+\) et inchangés depuis/)).toBeInTheDocument();
    const code = screen.getByText(/print\(sys\.argv\[1\]\)/);
    expect(code).not.toBeVisible();
    await user.click(screen.getByText('Voir le code de scripts/verifier.py'));
    expect(code).toBeVisible();
  });

  it('ne s’affiche que pour un script', () => {
    useChat.setState({
      confirm: {
        confirm_id: 'd1',
        kind: 'delete_skill',
        name: 'verif-cas',
        description: null,
        source: null,
      },
    });
    render(<ConfirmSkillScriptDialog />);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
