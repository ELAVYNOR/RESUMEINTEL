import { useEffect, useRef, useState, type ChangeEvent, type CSSProperties } from "react";
import axios from "axios";
import { Briefcase, Eye, Image, Info, Save, Trash2, Upload, User } from "lucide-react";

import Button from "../../components/ui/Button";
import { CardHead, Checklist, IconInput, PageHead, type Step } from "../../components/PageKit";
import { useApp, type Page } from "../../context/AppContext";
import { useToast } from "../../context/ToastContext";
import { initials } from "../../utils/format";
import { hasSkills } from "../../utils/skills";
import { getContact } from "../../services/contact";
import { getEducation } from "../../services/education";
import { getExperience } from "../../services/experience";
import { getProjects } from "../../services/projects";
import { getSkills } from "../../services/skills";
import { deletePhoto, getProfile, photoUrl, saveProfile, uploadPhoto } from "../../services/personal";

const MAX_PHOTO_BYTES = 5 * 1024 * 1024;

export default function ProfileModule() {
  const toast = useToast();
  const { setPage } = useApp();
  const [profile, setProfile] = useState<any>({});
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState<boolean[]>([false, false, false, false, false]);
  const fileRef = useRef<HTMLInputElement>(null);
  const [photoVersion, setPhotoVersion] = useState(() => Date.now());
  const [hasPhoto, setHasPhoto] = useState(false);
  const [uploading, setUploading] = useState(false);

  async function onPhotoChosen(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!["image/png", "image/jpeg"].includes(file.type)) {
      toast.error("Use a PNG or JPG photo.");
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      toast.error("The photo must be 5 MB or smaller.");
      return;
    }
    setUploading(true);
    try {
      await uploadPhoto(file);
      setPhotoVersion(Date.now());
      toast.success("Photo saved.");
    } catch (error) {
      const detail = axios.isAxiosError(error) ? error.response?.data?.detail : null;
      toast.error(typeof detail === "string" ? detail : "Could not upload the photo.");
    } finally {
      setUploading(false);
    }
  }

  async function removePhoto() {
    try {
      await deletePhoto();
      setHasPhoto(false);
      setPhotoVersion(Date.now());
      toast.success("Photo removed.");
    } catch (error) {
      console.error(error);
      toast.error("Could not remove the photo.");
    }
  }

  useEffect(() => { void load(); }, []);

  async function loadProgress() {
    const results = await Promise.allSettled([
      getProfile(), getContact(), getEducation(), getExperience(), getProjects(), getSkills(),
    ]);
    const [p, c, education, experience, projects, skills] = results.map((result) =>
      result.status === "fulfilled" ? result.value as any : undefined
    );
    setDone([
      Boolean(p?.first_name && p?.last_name && p?.professional_title),
      Boolean(c?.email && c?.phone),
      Boolean(education?.length),
      Boolean(experience?.length || projects?.length),
      Boolean(skills && hasSkills(skills)),
    ]);
  }

  async function load() {
    void loadProgress();
    try {
      setProfile(await getProfile());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your profile. Check that the backend is running.");
    }
  }

  async function save() {
    if (!profile.first_name?.trim()) {
      toast.error("First name is required.");
      return;
    }
    if (!profile.last_name?.trim()) {
      toast.error("Last name is required.");
      return;
    }
    if (!profile.professional_title?.trim()) {
      toast.error("Professional title is required.");
      return;
    }
    setSaving(true);
    try {
      await saveProfile(profile);
      toast.success("Profile saved.");
      void loadProgress();
    } catch (error) {
      console.error(error);
      toast.error("Could not save your profile. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  const fullName = [profile.first_name, profile.last_name].filter(Boolean).join(" ");
  const steps: Step[] = (
    [
      ["Add basic information", "profile"],
      ["Add contact details", "contact"],
      ["Add education", "education"],
      ["Add experience (or projects)", "experience"],
      ["Add technical skills", "skills"],
    ] as [string, Page][]
  ).map(([label, page], index) => ({ label, done: done[index], onClick: () => setPage(page) }));
  const percentage = Math.round((done.filter(Boolean).length / done.length) * 100);
  const set = (field: string) => (event: ChangeEvent<HTMLInputElement>) =>
    setProfile({ ...profile, [field]: event.target.value });

  return (
    <div className="pg">
      <PageHead icon={User} title="Profile" text="Your name and professional title appear at the very top of your resume.">
        <div className="pg-ringbox">
          <div className="pg-ring" style={{ "--p": percentage } as CSSProperties}><b>{percentage}%</b></div>
          <div>
            <strong>Profile Completion</strong>
            <span>Complete your profile to generate a stronger, ATS-friendly resume.</span>
          </div>
        </div>
      </PageHead>

      <div className="pg-grid" data-kind="profile">
        <section className="pg-card pg-basic">
          <CardHead icon={Info} title="Basic Information" text="Add your name and professional identity as you want it to appear on your resume." />
          <div className="pg-form">
            <IconInput label="First Name" required icon={<User size={19} />} autoComplete="given-name" value={profile.first_name || ""} onChange={set("first_name")} />
            <IconInput label="Last Name" required icon={<User size={19} />} autoComplete="family-name" value={profile.last_name || ""} onChange={set("last_name")} />
            <IconInput label="Professional Title" required wide icon={<Briefcase size={19} />} value={profile.professional_title || ""} onChange={set("professional_title")} />
            <div className="pg-examples">
              <span>For example: AI &amp; Machine Learning Student</span>
              <span>Python Developer</span>
              <span>Software Engineer</span>
            </div>
          </div>
          <div className="pg-foot">
            <Button icon={<Save size={18} />} loading={saving} onClick={save}>Save Profile</Button>
          </div>
        </section>

        <aside>
          <section className="pg-card">
            <CardHead icon={Image} title="Profile Photo" text="Used on the resume that includes a photo. PNG or JPG, up to 5 MB." />
            <div className="pg-photo">
              <figure>
                <img src={photoUrl(photoVersion)} alt="Your profile" onLoad={() => setHasPhoto(true)} onError={() => setHasPhoto(false)} style={{ display: hasPhoto ? "block" : "none" }} />
                {!hasPhoto && "No photo yet"}
              </figure>
              <div>
                <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,image/png,image/jpeg" onChange={onPhotoChosen} hidden />
                <Button icon={<Upload size={17} />} loading={uploading} onClick={() => fileRef.current?.click()}>
                  {hasPhoto ? "Change Photo" : "Upload Photo"}
                </Button>
                {hasPhoto && <Button variant="secondary" icon={<Trash2 size={17} />} onClick={removePhoto}>Remove</Button>}
              </div>
            </div>
          </section>

          <section className="pg-card">
            <CardHead icon={Eye} title="Profile Preview" text="How your name and title will appear on your resume." />
            <div className="pg-preview">
              <span>{initials(profile.first_name, profile.last_name)}</span>
              <div><strong>{fullName || "Your name"}</strong><p>{profile.professional_title || "Your professional title"}</p></div>
            </div>
          </section>

          <Checklist title="Profile Checklist" steps={steps} />
        </aside>
      </div>
    </div>
  );
}
