import axios from "axios";

export type AuthConfig = {
  mode: "local" | "production";
  google_client_id: string | null;
};

export type User = { email: string; name: string; picture?: string | null };

export const getAuthConfig = async (): Promise<AuthConfig> =>
  (await axios.get("/auth/config")).data;

export const getMe = async (): Promise<User | null> => {
  try {
    return (await axios.get("/auth/me")).data;
  } catch {
    return null;
  }
};

export const loginWithGoogle = async (credential: string): Promise<User> =>
  (await axios.post("/auth/google", { credential })).data;

export const logout = async () => {
  await axios.post("/auth/logout");
};

export const registerAccount = async (
  name: string,
  email: string,
  password: string
): Promise<User> =>
  (await axios.post("/auth/register", { name, email, password })).data;

export const loginWithPassword = async (
  email: string,
  password: string
): Promise<User> => (await axios.post("/auth/login", { email, password })).data;
