import axios from "axios";

export type KeyProvider = "gemini" | "meta" | "openrouter";

export type KeyStatus = {
  saved: boolean;
  hint: string | null;
  model: string | null;
};

export type KeysResponse = {
  mode: "local" | "production";
  providers: Record<KeyProvider, KeyStatus>;
};

// The key travels only in the request body over HTTPS. It is never put in
// a URL, never stored in the browser, and never returned by the server.
export const getKeys = async (): Promise<KeysResponse> =>
  (await axios.get("/keys")).data;

export const saveKey = async (
  provider: KeyProvider,
  api_key: string,
  model?: string
): Promise<KeyStatus> =>
  (await axios.put(`/keys/${provider}`, { api_key, model: model || null })).data;

export const deleteKey = async (provider: KeyProvider): Promise<KeyStatus> =>
  (await axios.delete(`/keys/${provider}`)).data;
