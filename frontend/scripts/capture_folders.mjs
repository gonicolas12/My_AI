// Dossiers de conversations de la barre latérale, à la vraie souris de Chromium :
// création au clic droit, menu « Déplacer vers », glisser-déposer, repli retenu,
// renommage, suppression. S'arrête sur la première étape qui ne donne pas ce qu'il faut.
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

import { composer, openDemo, openSidebar, usage, waitIdle, waitReady } from './lib.mjs';

const [url, out = 'captures/dossiers'] = process.argv.slice(2);
if (!url) usage('node scripts/capture_folders.mjs URL [DOSSIER]');
mkdirSync(out, { recursive: true });

const { browser, page } = await openDemo(url);
const errors = [];
page.on('pageerror', (error) => errors.push(String(error)));
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(message.text());
});

const bar = page.locator('aside[aria-label="Barre latérale"]');
const row = (name) => bar.locator('li button', { hasText: name }).first();
const field = page.getByRole('textbox', { name: 'Nom du dossier' });
const entry = (name) => page.getByRole('menuitem', { name, exact: true });
const shot = (name) => page.screenshot({ path: join(out, `${name}.png`) });

/** Dossiers et conversations affichés, les premières avec ce qu'elles contiennent */
const tree = () =>
  page.evaluate(() => {
    const name = (li) => li.querySelector('span.truncate')?.textContent ?? '';
    const list = document.querySelector('aside ul');
    return [...list.children]
      .filter((li) => li.querySelector('button'))
      .map((li) => {
        const inside = li.querySelector(':scope > ul');
        const open = li.querySelector('button[aria-expanded]')?.getAttribute('aria-expanded');
        if (!open) return name(li);
        const names = [...(inside?.children ?? [])].filter((item) => item.draggable).map(name);
        return `${name(li)}${open === 'true' ? '/' : '(replié)'}${names.join(',')}`;
      });
  });

async function expectTree(step, expected) {
  const wanted = JSON.stringify(expected);
  let seen = '';
  for (let tries = 0; tries < 40; tries += 1) {
    seen = JSON.stringify(await tree());
    if (seen === wanted) {
      console.log(`ok   ${step} : ${seen}`);
      return;
    }
    await page.waitForTimeout(100);
  }
  await shot('echec');
  throw new Error(`${step} : attendu ${wanted}, affiché ${seen}`);
}

async function ask(text) {
  await composer(page).fill(text);
  await page.keyboard.press('Enter');
  await page.waitForTimeout(400);
  await waitIdle(page);
  await page.waitForTimeout(500);
}

async function drag(from, to) {
  const a = await from.boundingBox();
  const b = await to.boundingBox();
  await page.mouse.move(a.x + 30, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(a.x + 40, a.y + a.height / 2 + 6, { steps: 3 });
  await page.mouse.move(b.x + 60, b.y + b.height / 2, { steps: 8 });
}

await waitReady(page);
await openSidebar(page);
for (const text of ['Recette de tarte', 'Tri en Python', 'Voyage à Lisbonne']) {
  await page.keyboard.press('Control+n');
  await page.waitForTimeout(300);
  await ask(text);
}
await expectTree('trois conversations', ['Voyage à Lisbonne', 'Tri en Python', 'Recette de tarte']);
await shot('1-sans-dossier');

// Clic droit dans le vide de la liste, puis près du bas de la barre
const box = await bar.boundingBox();
await page.mouse.click(box.x + 120, box.y + 520, { button: 'right' });
await entry('Nouveau dossier').waitFor();
await shot('2-clic-droit-barre');
await entry('Nouveau dossier').click();
await page.waitForTimeout(200);
if (!(await field.evaluate((input) => input === document.activeElement))) {
  throw new Error('le champ du nouveau dossier n’a pas le focus');
}
await shot('3-champ-nouveau-dossier');
await page.keyboard.type('Développement & scripts 🐍');
await page.keyboard.press('Enter');
await expectTree('dossier créé au clic droit', [
  'Développement & scripts 🐍/',
  'Voyage à Lisbonne',
  'Tri en Python',
  'Recette de tarte',
]);

// Menu d'une conversation : sous-menu, dossier existant puis nouveau dossier
await row('Tri en Python').click({ button: 'right' });
await entry('Déplacer vers').hover();
await entry('Développement & scripts 🐍').waitFor();
await page.waitForTimeout(250);
await shot('4-deplacer-vers');
await entry('Développement & scripts 🐍').click();
await expectTree('rangée par le menu', [
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
  'Recette de tarte',
]);
await row('Recette de tarte').click({ button: 'right' });
await entry('Déplacer vers').hover();
await entry('Nouveau dossier').click();
await page.waitForTimeout(200);
await page.keyboard.type('Cuisine');
await page.keyboard.press('Enter');
await expectTree('nouveau dossier depuis une conversation', [
  'Cuisine/Recette de tarte',
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
]);

// Glisser-déposer : vers un dossier, d'un dossier à l'autre, puis hors des dossiers
await drag(row('Voyage à Lisbonne'), row('Cuisine'));
await page.waitForTimeout(150);
await shot('5-glisser');
await page.mouse.up();
await expectTree('glissée dans un dossier', [
  'Cuisine/Voyage à Lisbonne,Recette de tarte',
  'Développement & scripts 🐍/Tri en Python',
]);
await shot('6-ranges');
await drag(row('Voyage à Lisbonne'), row('Développement'));
await page.mouse.up();
await expectTree('glissée d’un dossier à l’autre', [
  'Cuisine/Recette de tarte',
  'Développement & scripts 🐍/Voyage à Lisbonne,Tri en Python',
]);
const from = await row('Voyage à Lisbonne').boundingBox();
await page.mouse.move(from.x + 30, from.y + 10);
await page.mouse.down();
await page.mouse.move(from.x + 40, from.y + 20, { steps: 3 });
await page.mouse.move(box.x + 120, box.y + 520, { steps: 8 });
await page.waitForTimeout(150);
await shot('7-sortir-du-dossier');
await page.mouse.up();
await expectTree('glissée hors des dossiers', [
  'Cuisine/Recette de tarte',
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
]);

// Repli, retenu au rechargement ; la conversation ouverte reste signalée
await row('Recette de tarte').click();
await row('Cuisine').click();
await expectTree('dossier replié', [
  'Cuisine(replié)',
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
]);
await page.waitForTimeout(700);
await page.reload();
await waitReady(page);
await openSidebar(page);
await expectTree('repli retenu après un rechargement', [
  'Cuisine(replié)',
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
]);
await page.mouse.move(800, 300);
await shot('8-replie');

// Une réponse enregistre la conversation : elle reste dans son dossier
await ask('Et avec des poires ?');
await row('Cuisine').click();
await expectTree('rangée après une réponse', [
  'Cuisine/Recette de tarte',
  'Développement & scripts 🐍/Tri en Python',
  'Voyage à Lisbonne',
]);

// Renommer par le menu, retirer, supprimer (les conversations restent)
await row('Cuisine').click({ button: 'right' });
await entry('Supprimer').waitFor();
await shot('9-menu-dossier');
await entry('Renommer').click();
await page.waitForTimeout(200);
await page.keyboard.type('Zeste');
await page.keyboard.press('Enter');
await expectTree('dossier renommé', [
  'Développement & scripts 🐍/Tri en Python',
  'Zeste/Recette de tarte',
  'Voyage à Lisbonne',
]);
await row('Tri en Python').click({ button: 'right' });
await entry('Retirer du dossier').click();
await row('Zeste').click({ button: 'right' });
await entry('Supprimer').click();
await page.getByRole('dialog').waitFor();
await page.waitForTimeout(250);
await shot('10-supprimer-dossier');
await page.getByRole('dialog').getByRole('button', { name: 'Supprimer' }).click();
await expectTree('dossier supprimé, conversations gardées', [
  'Développement & scripts 🐍/',
  'Recette de tarte',
  'Voyage à Lisbonne',
  'Tri en Python',
]);
await page.mouse.click(box.x + 120, box.y + 520);
await composer(page).fill('la page répond encore');
await shot('11-fin');

await browser.close();
if (errors.length) {
  console.error('Erreurs de la page :', errors);
  process.exit(1);
}
console.log('Aucune erreur dans la console');
