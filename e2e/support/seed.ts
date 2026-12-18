import fs from 'node:fs';
import path from 'node:path';

type SeedAccount = {
  id: string;
  role: string;
  assigned: boolean;
  label: string;
};

type SeedScenario = {
  name: string;
  accounts: string[];
  provider_outcomes: string[];
  dependency_states: string[];
  application_outcomes: string[];
};

type FeatureSeed = {
  feature_id: string;
  accounts: SeedAccount[];
  scenarios: Record<string, SeedScenario[]>;
};

const seedPath = path.resolve(
  __dirname,
  '../fixtures/feat-001-company-sso-login-page.seed.json',
);

export function readFeatureSeed(): FeatureSeed {
  return JSON.parse(fs.readFileSync(seedPath, 'utf8')) as FeatureSeed;
}

export function getScenario(facId: string, name: string): SeedScenario {
  const seed = readFeatureSeed();
  const scenario = seed.scenarios[facId]?.find((item) => item.name === name);

  if (!scenario) {
    throw new Error(`Seed scenario not found for ${facId}: ${name}`);
  }

  return scenario;
}

export function getAccount(accountId: string): SeedAccount {
  const seed = readFeatureSeed();
  const account = seed.accounts.find((item) => item.id === accountId);

  if (!account) {
    throw new Error(`Seed account not found: ${accountId}`);
  }

  return account;
}
