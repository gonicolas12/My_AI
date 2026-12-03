/*
 * Lignes « nom = valeur » du formulaire d'un serveur MCP (variables
 * d'environnement, en-têtes HTTP) : une valeur déjà enregistrée n'est jamais
 * renvoyée par le serveur ; laissée vide, elle est gardée (envoyée à null).
 */

export interface KeyValueRow {
  id: number;
  key: string;
  value: string;
  /** Déjà enregistrée : sa valeur est gardée si le champ reste vide */
  kept: boolean;
}

let rowIds = 0;

export const keyValueRow = (key = '', value = '', kept = false): KeyValueRow => ({
  id: (rowIds += 1),
  key,
  value,
  kept,
});

export const rowsOf = (values: Record<string, string>) =>
  Object.entries(values).map(([key, value]) => keyValueRow(key, value));

/** Valeurs envoyées au serveur : null pour une valeur enregistrée laissée vide */
export function rowValues(rows: KeyValueRow[]): Record<string, string | null> {
  const values: Record<string, string | null> = {};
  for (const row of rows) {
    const key = row.key.trim();
    if (key) values[key] = row.kept && row.value === '' ? null : row.value;
  }
  return values;
}
