import { useEffect, useState, type ChangeEvent } from "react";
import { Building2, ExternalLink, Eye, Globe, Link, Mail, Map, MapPin, PhoneCall, Save } from "lucide-react";

import Button from "../../components/ui/Button";
import { CardHead, Checklist, IconInput, PageHead } from "../../components/PageKit";
import { useToast } from "../../context/ToastContext";
import { isWebUrl } from "../../utils/urls";
import { getContact, saveContact } from "../../services/contact";

const Github = ({ size = 18 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
    <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.5 7.5 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8 8 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
  </svg>
);

const Linkedin = ({ size = 18 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M3 9h4v12H3zM5 2.8a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6zM10 9h3.8v1.7c.6-1 2-2 3.9-2 4 0 4.3 2.6 4.3 6V21h-4v-5.6c0-1.4 0-3-1.9-3s-2.1 1.4-2.1 2.9V21h-4z" />
  </svg>
);

const STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"];
const COUNTRIES = ["India", "United States", "United Kingdom", "Canada", "Australia", "Germany", "Singapore", "United Arab Emirates"];
const short = (url: string) => url.replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/+$/, "");

export default function ContactModule() {
  const toast = useToast();
  const [contact, setContact] = useState<any>({});
  const [saving, setSaving] = useState(false);
  useEffect(() => { void load(); }, []);

  async function load() {
    try {
      setContact(await getContact());
    } catch (error) {
      console.error(error);
      toast.error("Could not load your contact details. Check that the backend is running.");
    }
  }

  async function save() {
    const usesHttpsHost = (value: string, domain: string) => {
      try {
        const url = new URL(value);
        return url.protocol === "https:" &&
          (url.hostname.toLowerCase() === domain || url.hostname.toLowerCase().endsWith(`.${domain}`));
      } catch {
        return false;
      }
    };
    if (!contact.email?.trim()) {
      toast.error("Email is required."); return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact.email)) {
      toast.error("Enter a valid email address."); return;
    }
    if (!contact.phone?.trim()) {
      toast.error("Phone number is required."); return;
    }
    const phone = contact.phone.replace(/\D/g, "");
    if (phone.length < 8 || phone.length > 15) {
      toast.error("Enter a phone number with 8 to 15 digits."); return;
    }
    if (contact.github && (!isWebUrl(contact.github) || !usesHttpsHost(contact.github, "github.com"))) {
      toast.error("GitHub URL must start with https://github.com/"); return;
    }
    if (contact.linkedin && (!isWebUrl(contact.linkedin) || !usesHttpsHost(contact.linkedin, "linkedin.com"))) {
      toast.error("Enter a LinkedIn URL such as https://linkedin.com/in/your-name"); return;
    }
    if (contact.portfolio && !isWebUrl(contact.portfolio)) {
      toast.error("Portfolio must be a valid URL."); return;
    }
    setSaving(true);
    try {
      await saveContact(contact);
      toast.success("Contact details saved.");
    } catch (error) {
      console.error(error);
      toast.error("Could not save your contact details. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  function set(field: string) {
    return (event: ChangeEvent<HTMLInputElement>) => setContact({ ...contact, [field]: event.target.value });
  }

  const location = [contact.city, contact.state, contact.country].filter(Boolean).join(", ");
  const rows = [
    { icon: Mail, text: contact.email },
    { icon: PhoneCall, text: contact.phone },
    { icon: MapPin, text: location },
    { icon: Github, text: contact.github && short(contact.github), url: contact.github },
    { icon: Linkedin, text: contact.linkedin && short(contact.linkedin), url: contact.linkedin },
    { icon: Globe, text: contact.portfolio && short(contact.portfolio), url: contact.portfolio },
  ].filter((row) => row.text);
  const steps = [
    { label: "Add email address", done: Boolean(contact.email?.trim()) },
    { label: "Add phone number", done: Boolean(contact.phone?.trim()) },
    { label: "Add location (city, state, country)", done: Boolean(contact.city && contact.state && contact.country) },
    { label: "Add at least one online profile", done: Boolean(contact.github || contact.linkedin || contact.portfolio) },
  ];

  return (
    <div className="pg">
      <PageHead icon={Mail} title="Contact" text="Recruiters use these details to reach you. They appear in your resume header." />
      <div className="pg-grid" data-kind="contact">
        <section className="pg-card">
          <div className="pg-section">
            <CardHead icon={PhoneCall} title="Reach You" text="Primary contact details for recruiters." />
            <div className="pg-form">
              <IconInput label="Email" required icon={<Mail size={18} />} type="email" autoComplete="email" value={contact.email || ""} onChange={set("email")} />
              <IconInput label="Phone" required icon={<PhoneCall size={18} />} hint="8 to 15 digits" type="tel" autoComplete="tel" value={contact.phone || ""} onChange={set("phone")} />
            </div>
          </div>
          <div className="pg-section">
            <CardHead icon={MapPin} title="Location" text="Your current location details." />
            <div className="pg-form">
              <IconInput label="City" icon={<Building2 size={18} />} value={contact.city || ""} onChange={set("city")} />
              <IconInput label="State" icon={<Map size={18} />} chevron options={STATES} value={contact.state || ""} onChange={set("state")} />
              <IconInput label="Country" icon={<Globe size={18} />} chevron options={COUNTRIES} value={contact.country || ""} onChange={set("country")} />
            </div>
          </div>
          <div className="pg-section">
            <CardHead icon={Link} title="Online Profiles" text="Add your professional online presence (optional but recommended)." />
            <div className="pg-form">
              <IconInput label="GitHub" icon={<Github />} link hint="Starts with https://github.com/" type="url" value={contact.github || ""} onChange={set("github")} />
              <IconInput label="LinkedIn" icon={<Linkedin />} link hint="LinkedIn profile URL" type="url" value={contact.linkedin || ""} onChange={set("linkedin")} />
              <IconInput label="Portfolio" wide icon={<Globe size={18} />} link type="url" value={contact.portfolio || ""} onChange={set("portfolio")} />
            </div>
          </div>
          <div className="pg-foot"><Button icon={<Save size={18} />} loading={saving} onClick={save}>Save Contact</Button></div>
        </section>
        <aside>
          <section className="pg-card">
            <CardHead icon={Eye} title="Contact Preview" text="How your contact details will appear on your resume." />
            <ul className="pg-contacts">
              {rows.length === 0 && <li>Nothing added yet</li>}
              {rows.map(({ icon: Icon, text, url }, index) => (
                <li key={index}>
                  <Icon size={19} /><span>{text}</span>
                  {url && isWebUrl(url) && <a href={url} target="_blank" rel="noreferrer" aria-label={`Open ${text}`}><ExternalLink size={15} /></a>}
                </li>
              ))}
            </ul>
          </section>
          <Checklist title="Completion" steps={steps} />
        </aside>
      </div>
    </div>
  );
}
