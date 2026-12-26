import axios from "axios";

const API = "/projects";

export const getProjects = async () =>
  (await axios.get(API)).data;

export const addProject = async (data: any) =>
  (await axios.post(API, data)).data;

export const updateProject = async (
  id: string,
  version: string,
  data: any
) =>
  (await axios.put(`${API}/${id}`, data, { params: { version } })).data;

export const setProjectSelected = async (
  id: string,
  enabled: boolean
) =>
  (await axios.patch(`${API}/${id}/selection`, { enabled })).data;

export const deleteProject = async (
  id: string,
  version: string
) =>
  (await axios.delete(`${API}/${id}`, { params: { version } })).data;