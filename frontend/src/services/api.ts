import axios from "axios";

const API = "";

export type ResumeLevel = "Fresher" | "Junior";
export type Provider = "gemini" | "meta" | "openrouter";
export type ProfileType = "fresher" | "experienced";

export type ProviderInfo = { available: boolean; model: string };

export type ProviderStatus = {
  default: Provider;
  gemini: ProviderInfo;
  meta: ProviderInfo;
  openrouter: ProviderInfo;
};

export const getProviders = async (): Promise<ProviderStatus> => {
  const res = await axios.get(`${API}/ai/providers`);
  return res.data;
};

export const generateResume = async (
  job_description: string,
  highlight: boolean = true,
  provider?: Provider,
  profile_type: ProfileType = "fresher",
  include_photo: boolean = true
) => {
  const res = await axios.post(`${API}/generate`, {
    job_description,
    highlight,
    provider,
    profile_type,
    include_photo,
  });

  return res.data;
};

export const generateResumeFromTitle = async (
  title: string,
  level: ResumeLevel = "Fresher",
  highlight: boolean = true,
  provider?: Provider,
  profile_type: ProfileType = "fresher",
  include_photo: boolean = true
) => {
  const res = await axios.post(`${API}/generate/title`, {
    title,
    level,
    highlight,
    provider,
    profile_type,
    include_photo,
  });

  return res.data;
};

export const generateDefaultResume = async (
  provider?: Provider,
  profile_type: ProfileType = "fresher",
  include_photo: boolean = true
) => {
  const res = await axios.post(`${API}/generate/default`, { provider, profile_type, include_photo });

  return res.data;
};
