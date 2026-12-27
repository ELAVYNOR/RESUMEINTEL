import { useEffect, useState } from "react";
import {
  BookOpen,
  Brain,
  ChevronDown,
  CircleCheck,
  Cloud,
  CodeXml,
  Database,
  Layers,
  Plus,
  Save,
  Search,
  Shield,
  ToggleRight,
  Users,
  Wrench,
  X,
  type LucideIcon,
} from "lucide-react";

import Button from "../../components/ui/Button";
import Toggle from "../../components/ui/Toggle";
import { PageHead } from "../../components/PageKit";
import "../../components/career.css";
import { useToast } from "../../context/ToastContext";
import { getSkills, saveSkills } from "../../services/skills";

type Skill = {
  name: string;
  enabled: boolean;
};

type SkillCategory = {
  enabled: boolean;
  skills: Skill[];
};

type SkillsData = Record<string, SkillCategory>;

const CATEGORY_INFO: Record<string, [LucideIcon, string, string]> = {
  languages: [CodeXml, "Core programming languages you work with.", "Python, Java"],
  ai_ml: [Brain, "AI/ML frameworks, concepts and techniques.", "TensorFlow, RAG"],
  databases: [Database, "Databases and data storage technologies.", "PostgreSQL, MySQL"],
  tools: [Wrench, "Development, testing, deployment and productivity tools.", "Docker, Git, FastAPI"],
  security: [Shield, "Cybersecurity and security testing tools.", "Nmap, Wireshark"],
  cloud: [Cloud, "Cloud platforms and deployment services.", "AWS, Azure"],
  cs_fundamentals: [BookOpen, "Core computer science concepts.", "Operating Systems, DBMS"],
  soft_skills: [Users, "Professional and interpersonal skills.", "Communication, Teamwork"],
};

const CATEGORY_TITLES: Record<string, string> = {
  languages: "Programming Languages",
  ai_ml: "AI / Machine Learning",
  databases: "Databases",
  security: "Security",
  cs_fundamentals: "CS Fundamentals",
  tools: "Tools & Technologies",
  cloud: "Cloud",
  soft_skills: "Soft Skills",
};

const DEFAULT_SKILLS: SkillsData = {
  languages: { enabled: true, skills: [] },
  ai_ml: { enabled: true, skills: [] },
  databases: { enabled: true, skills: [] },
  security: { enabled: true, skills: [] },
  cs_fundamentals: { enabled: true, skills: [] },
  tools: { enabled: true, skills: [] },
  cloud: { enabled: true, skills: [] },
  soft_skills: { enabled: true, skills: [] },
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function normalizeSkills(data: unknown): SkillsData {
  if (!isRecord(data)) {
    return Object.fromEntries(
      Object.entries(DEFAULT_SKILLS).map(([category, value]) => [
        category,
        { ...value, skills: [] },
      ])
    );
  }

  const result: SkillsData = {};

  for (const [category, value] of Object.entries(data)) {
    if (Array.isArray(value)) {
      result[category] = {
        enabled: true,
        skills: value
          .filter((item): item is string => typeof item === "string")
          .map((name) => ({ name, enabled: true })),
      };
      continue;
    }

    if (!isRecord(value)) continue;

    const items = Array.isArray(value.skills) ? value.skills : [];
    result[category] = {
      enabled: value.enabled !== false,
      skills: items.flatMap((item): Skill[] => {
        if (typeof item === "string") return [{ name: item, enabled: true }];
        if (!isRecord(item) || typeof item.name !== "string") return [];
        return [{ name: item.name, enabled: item.enabled !== false }];
      }),
    };
  }

  for (const [category, value] of Object.entries(DEFAULT_SKILLS)) {
    if (!result[category]) result[category] = { ...value, skills: [] };
  }

  return result;
}

export default function SkillsModule() {
  const toast = useToast();
  const [skills, setSkills] = useState<SkillsData>(() => normalizeSkills(DEFAULT_SKILLS));
  const [values, setValues] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<Record<string, boolean>>({ languages: true });
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    void load();
  }, []);

  async function load() {
    try {
      const data = await getSkills();
      setSkills(normalizeSkills(data));
      setDirty(false);
    } catch (error) {
      console.error("Failed to load skills:", error);
      toast.error("Could not load skills. Please try again.");
    }
  }

  function updateCategory(
    category: string,
    update: (current: SkillCategory) => SkillCategory
  ) {
    setDirty(true);
    setSkills((current) => ({
      ...current,
      [category]: update(current[category] ?? { enabled: true, skills: [] }),
    }));
  }

  function toggleCategory(category: string, enabled: boolean) {
    updateCategory(category, (current) => ({ ...current, enabled }));
  }

  function toggleSkill(category: string, index: number, enabled: boolean) {
    updateCategory(category, (current) => ({
      ...current,
      skills: current.skills.map((skill, i) =>
        i === index ? { ...skill, enabled } : skill
      ),
    }));
  }

  function add(category: string) {
    const value = (values[category] ?? "").trim();
    if (!value) return;

    const newNames = value
      .split(/[\n,]+/)
      .map((name) => name.trim())
      .filter(Boolean);

    updateCategory(category, (current) => {
      const existing = new Set(
        current.skills.map((skill) => skill.name.trim().toLowerCase())
      );
      const additions = newNames
        .filter((name) => {
          const key = name.toLowerCase();
          if (existing.has(key)) return false;
          existing.add(key);
          return true;
        })
        .map((name) => ({ name, enabled: true }));

      return { ...current, skills: [...current.skills, ...additions] };
    });
    setValues((current) => ({ ...current, [category]: "" }));
  }

  function remove(category: string, index: number) {
    updateCategory(category, (current) => ({
      ...current,
      skills: current.skills.filter((_, i) => i !== index),
    }));
  }

  async function save() {
    setSaving(true);
    try {
      await saveSkills(skills);
      setDirty(false);
      toast.success("Skills saved.");
    } catch (error) {
      console.error("Failed to save skills:", error);
      toast.error("Could not save skills. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  const categories = Object.keys(skills);
  const allOpen = categories.every((category) => open[category]);

  function toggleAll() {
    const next: Record<string, boolean> = {};
    categories.forEach((category) => {
      next[category] = !allOpen;
    });
    setOpen(next);
  }

  const allSkills = categories.flatMap((category) => skills[category].skills);
  const chosen = categories.reduce(
    (total, category) =>
      total +
      (skills[category].enabled
        ? skills[category].skills.filter((skill) => skill.enabled).length
        : 0),
    0
  );

  function render(category: string, title: string) {
    const categoryData = skills[category];
    if (!categoryData) return null;

    const isOpen = Boolean(open[category]);
    const selected = categoryData.skills.filter((skill) => skill.enabled).length;
    const [Icon, about, example] = CATEGORY_INFO[category] ?? [Layers, "", ""];

    return (
      <section className="pg-card pg-cat" key={category}>
        <div className="pg-cat__head">
          <button
            type="button"
            className="pg-cat__trigger"
            aria-expanded={isOpen}
            aria-controls={`skills-${category}`}
            onClick={() =>
              setOpen((current) => ({ ...current, [category]: !current[category] }))
            }
          >
            <i><Icon size={24} /></i>
            <span>
              <strong>{title}</strong>
              <em>
                {categoryData.skills.length === 0
                  ? "Empty"
                  : `${selected} of ${categoryData.skills.length} selected`}
              </em>
              <small>{about}</small>
            </span>
            <ChevronDown size={20} aria-hidden="true" />
          </button>
          <Toggle
            checked={categoryData.enabled}
            onChange={(event) => toggleCategory(category, event.target.checked)}
            aria-label={`Show ${title} on resume`}
          >
            <span className="hide-xs">Show on resume</span>
          </Toggle>
        </div>

        {isOpen && (
          <div id={`skills-${category}`}>
            <div className="pg-add">
              <div className="pg-input">
                <Search size={17} />
                <input
                  placeholder={`Add skills, separated by commas${example ? ` (e.g., ${example})` : ""}`}
                  aria-label={`Add skills to ${title}`}
                  value={values[category] ?? ""}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      add(category);
                    }
                  }}
                  onChange={(event) =>
                    setValues((current) => ({ ...current, [category]: event.target.value }))
                  }
                />
              </div>
              <Button
                variant="secondary"
                icon={<Plus size={16} />}
                onClick={() => add(category)}
              >
                Add Skills
              </Button>
            </div>

            {categoryData.skills.length === 0 ? (
              <p className="pg-none">No skills added yet. Type a skill above and press Enter.</p>
            ) : (
              <ul className="skill-chips">
                {categoryData.skills.map((skill, index) => (
                  <li
                    key={`${skill.name}-${index}`}
                    className="skill-chip"
                    data-disabled={!categoryData.enabled}
                  >
                    <label>
                      <input
                        type="checkbox"
                        checked={skill.enabled}
                        disabled={!categoryData.enabled}
                        onChange={(event) =>
                          toggleSkill(category, index, event.target.checked)
                        }
                      />
                      <span>{skill.name}</span>
                    </label>
                    <button
                      type="button"
                      aria-label={`Remove ${skill.name}`}
                      onClick={() => remove(category, index)}
                    >
                      <X size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>
    );
  }

  const tiles: [LucideIcon, number, string, string][] = [
    [Layers, categories.length, "Skill Categories", "violet"],
    [CodeXml, allSkills.length, "Total Skills", "blue"],
    [CircleCheck, chosen, "Selected Skills", "amber"],
  ];

  return (
    <div className="pg pg-skills">
      <PageHead
        icon={CodeXml}
        title="Technical Skills"
        text="Tick the skills you want on your resume. Unticked skills stay saved but are left out."
      >
        <Button variant="secondary" icon={<Layers size={16} />} onClick={toggleAll}>
          {allOpen ? "Collapse All" : "Expand All"}
        </Button>
      </PageHead>

      <div className="pg-tiles">
        {tiles.map(([Icon, value, label, tone]) => (
          <div className="pg-tile" data-tone={tone} key={label}>
            <i><Icon size={28} /></i>
            <span><b>{value}</b>{label}</span>
          </div>
        ))}
        <div className="pg-tile" data-tone="green">
          <i><ToggleRight size={28} /></i>
          <span><b>Resume Visibility</b>Control which skills appear on your resume</span>
        </div>
      </div>

      {categories.map((category) =>
        render(category, CATEGORY_TITLES[category] ?? category)
      )}

      <div className="savebar">
        <span className="savebar__text">
          <span className="dot" data-tone={dirty ? "warn" : "ok"} />
          {dirty ? "You have unsaved changes" : "All changes saved"}
        </span>
        <Button
          icon={<Save size={16} />}
          loading={saving}
          disabled={!dirty}
          onClick={save}
        >
          Save all skills
        </Button>
      </div>
    </div>
  );
}
