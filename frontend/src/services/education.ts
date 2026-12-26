import axios from "axios";

const API = "/education";

export const getEducation = async () =>
  (await axios.get(API)).data;

export const addEducation = async (data: any) =>
  (await axios.post(API, data)).data;

export const updateEducation = async (
  id: string,
  data: any
) =>
  (await axios.put(`${API}/${encodeURIComponent(id)}`, data)).data;

export const deleteEducation = async (
  id: string
) =>
  (await axios.delete(`${API}/${encodeURIComponent(id)}`)).data;