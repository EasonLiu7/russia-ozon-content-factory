export type AuthenticatedUser = {
  account_id: string;
  email: string;
  roles: string[];
  capabilities: string[];
};

export type LoginCredentials = {
  email: string;
  password: string;
};
