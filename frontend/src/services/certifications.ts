import axios from "axios";

const API = "/certifications";

export const getCertifications = async () =>
  (await axios.get(API)).data;

export const addCertification = async (data: any) =>
  (await axios.post(API, data)).data;

export const deleteCertification = async (id: string) =>
  (await axios.delete(`${API}/${encodeURIComponent(id)}`)).data;

export const updateCertification = async (id: string, data: any) =>
  (await axios.put(`${API}/${encodeURIComponent(id)}`, data)).data;