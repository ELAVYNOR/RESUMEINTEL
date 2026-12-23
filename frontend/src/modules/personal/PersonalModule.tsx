import { useEffect, useRef, useState } from "react";
import axios from "axios";
import { ImagePlus, Save, Trash2 } from "lucide-react";

import Container from "../../components/ui/Container";
import SectionHeader from "../../components/ui/SectionHeader";
import Card from "../../components/ui/Card";
import Field from "../../components/ui/Field";
import Input from "../../components/ui/Input";
import Button from "../../components/ui/Button";

import { useToast } from "../../context/ToastContext";
import { initials } from "../../utils/format";

import {
  deletePhoto,
  getProfile,
  photoUrl,
  saveProfile,
  uploadPhoto,
} from "../../services/personal";

const MAX_PHOTO_BYTES = 5 * 1024 * 1024;

export default function ProfileModule() {
  const toast = useToast();
  const [profile, setProfile] = useState<any>({});
  const [saving, setSaving] = useState(false);

  const fileRef = useRef<HTMLInputElement>(null);
  const [photoVersion, setPhotoVersion] = useState(() => Date.now());
  const [hasPhoto, setHasPhoto] = useState(false);
  const [uploading, setUploading] = useState(false);

  async function onPhotoChosen(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // lets the same file be chosen again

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
      const detail = axios.isAxiosError(error)
        ? error.response?.data?.detail
        : null;
      toast.error(
        typeof detail === "string" ? detail : "Could not upload the photo."
      );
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

  useEffect(() => {
    load();
  }, []);

  async function load() {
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
    } catch (error) {
      console.error(error);
      toast.error("Could not save your profile. Please try again.");
    } finally {
      setSaving(false);
    }

  }

  const fullName = [profile.first_name, profile.last_name]
    .filter(Boolean)
    .join(" ");

  return (
    <Container>
      <SectionHeader
        title="Profile"
        subtitle="Your name and professional title appear at the very top of your resume."
      />

      <div className="split">
        <Card
          title="Basic information"
          footer={
            <Button
              icon={<Save size={16} />}
              loading={saving}
              onClick={save}
            >
              Save profile
            </Button>
          }
        >
          <div className="form-grid">
            <Field label="First name" required>
              <Input
                autoComplete="given-name"
                value={profile.first_name || ""}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    first_name: e.target.value,
                  })
                }
              />
            </Field>

            <Field label="Last name" required>
              <Input
                autoComplete="family-name"
                value={profile.last_name || ""}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    last_name: e.target.value,
                  })
                }
              />
            </Field>

            <Field
              label="Professional title"
              required
              wide
              hint="For example: AI & Machine Learning Student | Python Developer"
            >
              <Input
                value={profile.professional_title || ""}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    professional_title: e.target.value,
                  })
                }
              />
            </Field>
          </div>
        </Card>

        <aside className="split__aside">
          <Card
            title="Profile photo"
            description="Used on the resume that includes a photo. PNG or JPG, up to 5 MB."
          >
            <div className="user-chip" style={{ gap: 16 }}>
              <div
                style={{
                  width: 90,
                  height: 110,
                  flexShrink: 0,
                  overflow: "hidden",
                  borderRadius: 4,
                  border: "1px solid var(--line)",
                  display: "grid",
                  placeItems: "center",
                }}
              >
                <img
                  src={photoUrl(photoVersion)}
                  alt="Your profile"
                  onLoad={() => setHasPhoto(true)}
                  onError={() => setHasPhoto(false)}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    display: hasPhoto ? "block" : "none",
                  }}
                />
                {!hasPhoto && (
                  <span className="muted" style={{ fontSize: 12, padding: 6, textAlign: "center" }}>
                    No photo yet
                  </span>
                )}
              </div>

              <div style={{ display: "grid", gap: 8 }}>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".png,.jpg,.jpeg,image/png,image/jpeg"
                  onChange={onPhotoChosen}
                  hidden
                />

                <Button
                  size="sm"
                  icon={<ImagePlus size={14} />}
                  loading={uploading}
                  onClick={() => fileRef.current?.click()}
                >
                  {hasPhoto ? "Change photo" : "Upload your photo"}
                </Button>

                {hasPhoto && (
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={<Trash2 size={14} />}
                    onClick={removePhoto}
                  >
                    Remove
                  </Button>
                )}
              </div>
            </div>
          </Card>

          <Card title="How it looks">
            <div className="user-chip" style={{ gap: 16 }}>
              <span
                className="avatar"
                style={{ width: 56, height: 56, fontSize: 18 }}
              >
                {initials(profile.first_name, profile.last_name)}
              </span>

              <div>
                <div
                  style={{
                    fontFamily: "var(--font-display)",
                    fontSize: 26,
                    lineHeight: 1.1,
                  }}
                >
                  {fullName || "Your name"}
                </div>

                <div className="muted" style={{ marginTop: 4 }}>
                  {profile.professional_title || "Your professional title"}
                </div>
              </div>
            </div>
          </Card>
        </aside>
      </div>
    </Container>
  );
}
