export type BusinessSpaceAccess = {
  id: string;
  name: string;
  slug: string;
  platform_code: string;
};

export type OrganizationAccess = {
  id: string;
  name: string;
  slug: string;
  role: string;
  capabilities: string[];
  business_spaces: BusinessSpaceAccess[];
};

export type AuthenticatedUser = {
  account_id: string;
  email: string;
  roles: string[];
  capabilities: string[];
  organizations?: OrganizationAccess[];
  default_organization_id?: string | null;
};

export type LoginCredentials = {
  email: string;
  password: string;
};

export type ChangePasswordPayload = {
  current_password: string;
  new_password: string;
};
