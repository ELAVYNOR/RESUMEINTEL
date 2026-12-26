import axios from "axios";

const API = "/experience";

export const getExperience = async () =>
  (await axios.get(API)).data;

export const addExperience = async (data: any) =>
  (await axios.post(API, data)).data;

export const updateExperience = async (
  id: string,
  data: any
) =>
  (await axios.put(`${API}/${encodeURIComponent(id)}`, data)).data;

export const deleteExperience = async (
  id: string
) =>
  (await axios.delete(`${API}/${encodeURIComponent(id)}`)).data;