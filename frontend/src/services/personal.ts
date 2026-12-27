import axios from "axios";

const API = "";

export const getProfile = async () => {
    return (await axios.get(API + "/personal/")).data;
};

export const saveProfile = async (data:any) => {
    return (await axios.put(API + "/personal/", data)).data;
};

export const getSummary = async () => {
    return (await axios.get(API + "/summary/")).data;
};

export const saveSummary = async (data:any) => {
    return (await axios.put(API + "/summary/", data)).data;
};

export const improveSummary = async (text: string): Promise<string> => {
    return (await axios.post(API + "/ai/improve-summary", { text })).data.summary;
};

// ---- profile photo (PNG or JPG, up to 5 MB) ----
export const uploadPhoto = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return (await axios.post(API + "/personal/photo", form)).data;
};

export const deletePhoto = async () => {
    return (await axios.delete(API + "/personal/photo")).data;
};

// "version" changes after every upload so the browser reloads the image.
export const photoUrl = (version: number) =>
    `${API}/personal/photo?v=${version}`;

/** false only when the server says there is no photo; other errors count as "unknown" (true). */
export const hasPhoto = async (): Promise<boolean> => {
    try {
        await axios.get(API + "/personal/photo", { responseType: "blob" });
        return true;
    } catch (error) {
        return !(axios.isAxiosError(error) && error.response?.status === 404);
    }
};
