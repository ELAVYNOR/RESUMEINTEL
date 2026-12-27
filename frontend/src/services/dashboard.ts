import axios from "axios";
import { countSkills } from "../utils/skills";

const API = "";

export async function getDashboard() {
  const [projects, skills, certifications, achievements] =
    await Promise.all([
      axios.get(`${API}/projects/`),
      axios.get(`${API}/skills/`),
      axios.get(`${API}/certifications/`),
      axios.get(`${API}/achievements/`),
    ]);

  return {
    projects: projects.data.length,
    // Fixed: skills now arrive as { category: { enabled, skills: [] } },
    // so the old `list.length` produced NaN.
    skills: countSkills(skills.data),
    certifications: certifications.data.length,
    achievements: achievements.data.length,
  };
}

export type HistoryItem = {
  id: string;
  mode?: string;
  profile_type?: string;
  skills?: string[];
  names?: Record<string, string>;
  photo_html?: string | null;
  photo_pdf?: string | null;
  title: string;
  created: string;
  html: string | null;
  pdf: string | null;
};

export const getHistory = async (): Promise<HistoryItem[]> => {
  const { data } = await axios.get(`${API}/generate/history`);
  return Array.isArray(data) ? data : [];
};

export const deleteHistory = async (id: string) =>
  (await axios.delete(`${API}/generate/history/${encodeURIComponent(id)}`)).data;

export const deleteResumeVersion = async (id: string, variant: string) =>
  (await axios.delete(`${API}/generate/history/${encodeURIComponent(id)}`, { params: { variant } })).data;

export const renameResume = async (id: string, variant: string, title: string) =>
  (await axios.patch(`${API}/generate/history/${encodeURIComponent(id)}`, { variant, title })).data;
