/* global apex */
globalThis.InvoiceEditor = (() => {
    "use strict";
    const id = (name) => document.getElementById(name);
    const types = [["string", "Text"], ["date", "Date"], ["currency", "Amount"], ["year", "Year"]];
    const jsonTypes = [["any", "Any"], ["string", "String"], ["number", "Number"], ["boolean", "Boolean"]];
    const applicability = [["required", "Required"], ["optional", "Optional"]];
    const sources = [["extraction", "Extraction"], ["metadata", "Metadata"]];
    const alternateSource = new WeakMap();
    let draft, selectedId, selectedHash, savedSnapshot, modified = false, saving = false;
    const importKey = (token) => "invoice-template-import:" + token;

    function draftSnapshot() {
        const fields = draft.fields.map(field => [field.key, field.label, field.type, field.format || field.type,
            field.applicability, field.definition || "", field.labels, field.currency,
            field.field_source, field.json_path, field.json_type ?? "any"]);
        return JSON.stringify([id("inv-name").value.trim(), draft.direct_mode, fields]);
    }

    function saveUnavailable() {
        return saving || !modified;
    }

    function syncSaveButtons() {
        for (const button of document.querySelectorAll(".inv-template-save, .inv-field-save, .inv-template-leave-save")) {
            button.disabled = saveUnavailable();
        }
    }

    function updateDraftState() {
        modified = draftSnapshot() !== savedSnapshot;
        syncSaveButtons();
    }

    function message(text, error = false) {
        id("inv-message").textContent = text;
        id("inv-message").classList.toggle("inv-error", error);
    }

    function boundedText(value, max) {
        return typeof value === "string" && !!value.trim() && value.length <= max;
    }

    function validFieldKind(field) {
        const formats = {string:["string","year"], date:["date"], currency:["currency"]};
        return Object.hasOwn(formats, field.type) && formats[field.type].includes(field.format || field.type)
            && (!field.currency || (field.type === "currency" && /^[A-Z]{3}$/.test(field.currency)));
    }

    function validField(field, keys) {
        if (!field || !boundedText(field.label, 200) || !boundedText(field.key, 64)) return false;
        if (!/^[a-z][a-z0-9_]*$/.test(field.key) || keys.has(field.key) || !validFieldKind(field)) return false;
        return applicability.some(([value]) => value === field.applicability) && validSourceText(field);
    }

    function validSourceText(field) {
        if (field.field_source === "metadata") {
            return (field.labels === undefined || (Array.isArray(field.labels) && !field.labels.length))
                && (field.definition === undefined || field.definition === "");
        }
        if (field.field_source !== undefined && field.field_source !== "extraction") return false;
        if (field.definition !== undefined &&
            (typeof field.definition !== "string" || field.definition.length > 1000)) return false;
        return Array.isArray(field.labels) && field.labels.length > 0 && field.labels.length <= 25
            && field.labels.every(label => boundedText(label, 100));
    }

    function validateMapping({json_path: path, json_type, field_source}, index) {
        const type = json_type ?? "any";
        const field = "Field " + (index + 1);
        if (field_source === "extraction" && path != null) {
            throw Error(field + " cannot use a JSON path with an explicit Extraction source.");
        }
        if (!jsonTypes.some(([value]) => value === type) || (path == null && (type !== "any" || field_source === "metadata"))) {
            throw Error(field + " needs a JSON path and a valid JSON type.");
        }
        if (path != null) validatePathSteps(path, field);
    }

    function validatePathSteps(path, field) {
        if (typeof path !== "string" || path.length < 3 || path[0] !== "$" || new Blob([path]).size > 512) {
            throw Error(field + " needs a JSON path starting with $ and up to 512 bytes.");
        }
        // Match the key escaping and array paths produced by validate_metadata in uploads.sql.
        const step = /\.(?:[A-Za-z][A-Za-z0-9_]*|"((?:[^"\\\p{Cc}\p{Cs}]|\\["\\])+)")|\[(\*|0|[1-9]\d*)\]/uy;
        let depth = 0, wildcard;
        step.lastIndex = 1;
        while (step.lastIndex < path.length) {
            const part = step.exec(path);
            if (!part || (part[1] && /^[A-Za-z][A-Za-z0-9_]*$/.test(part[1]))) {
                throw Error(field + ' needs a path like $.customer.name, $."Order ID" or $.lines[*].code.');
            }
            if (++depth > 16) throw Error(field + " exceeds the 16-level JSON path limit.");
            if (part[2] !== undefined) {
                const all = part[2] === "*";
                if (wildcard !== undefined && wildcard !== all) {
                    throw Error(field + " cannot mix [*] and numeric array indexes.");
                }
                wildcard = all;
            }
        }
    }

    function validateTemplateHeader(value) {
        if (value?.direct_mode !== undefined && !["fields", "segments"].includes(value.direct_mode)) {
            throw Error("Choose field extraction or document segmentation.");
        }
        if (!value || !boundedText(value.name, 100) ||
            !Array.isArray(value.fields) ||
            (!value.fields.length && value.direct_mode !== "segments") || value.fields.length > 100) {
            throw Error("Enter a name and up to 100 fields. Field extraction requires at least one field.");
        }
    }

    function validate(value) {
        validateTemplateHeader(value);
        delete value.version;
        const keys = new Set();
        value.fields.forEach((field, i) => {
            if (field?.applicability === "conditional") field.applicability = "optional";
            if (!validField(field, keys)) {
                throw Error("Check the key, label, source, matching text and type of field " + (i + 1) + ".");
            }
            validateMapping(field, i);
            if (field.field_source === "extraction") delete field.field_source;
            if (field.field_source === "metadata") {
                delete field.labels;
                delete field.definition;
                field.json_type ??= "any";
            }
            keys.add(field.key);
        });
        if (value.direct_mode !== "segments" && !value.fields.some(field => field.field_source !== "metadata")) {
            throw Error("Choose Extraction for at least one field.");
        }
        if (new Blob([JSON.stringify(value)]).size > 250000) throw Error("The template exceeds 250 KB.");
        return value;
    }

    function element(tag, text) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function iconAction(icon, label, url) {
        const action = element(url ? "a" : "button");
        if (url) action.href = url;
        else action.type = "button";
        action.className = "inv-template-icon";
        action.title = label;
        action.setAttribute("aria-label", label);
        action.append(id("inv-icon-" + icon).content.cloneNode(true));
        return action;
    }

    function updateType(field, type) {
        field.type = type === "year" ? "string" : type;
        if (type === "year") field.format = "year";
        else delete field.format;
        if (type !== "currency") delete field.currency;
    }

    function cell(row, text) {
        const td = element("td", text);
        row.append(td);
        return td;
    }

    function fieldInput(field, key, options) {
        const multiline = key === "labels" || key === "definition";
        const input = element(options ? "select" : multiline ? "textarea" : "input");
        if (options) {
            options.forEach(([value, caption]) => input.add(new Option(caption, value)));
            input.value = key === "type" && field.format === "year" ? "year" : field[key] ?? options[0][0];
        } else if (key === "labels") {
            input.rows = 3;
            input.maxLength = 2524;
            input.value = (field.labels || []).join("\n");
        } else if (key === "definition") {
            input.rows = 3;
            input.maxLength = 1000;
            input.value = field.definition || "";
        } else {
            input.maxLength = key === "label" ? 200 : 64;
            input.value = field[key] || "";
        }
        return input;
    }

    function control(field, key, title, options, onChange) {
        const label = element("label");
        label.className = "inv-inset-label";
        label.append(element("span", title));
        const input = fieldInput(field, key, options);
        input.addEventListener(options ? "change" : "input", () => {
            if (onChange) onChange(input.value);
            else if (key === "labels") field.labels = input.value.split(/\r?\n/).map(text => text.trim()).filter(Boolean);
            else if (key === "type") updateType(field, input.value);
            else if (key === "definition" && !input.value.trim()) delete field.definition;
            else field[key] = input.value;
            updateDraftState();
        });
        label.append(input);
        if (key !== "labels") return label;
        const wrapper = element("div");
        const help = element("small", "One printed label per line.");
        help.id = "inv-labels-help-" + draft.fields.indexOf(field);
        input.setAttribute("aria-describedby", help.id);
        wrapper.append(label, help);
        return wrapper;
    }

    function jsonControls(field, index) {
        const wrapper = element("div");
        wrapper.className = "inv-json-path";
        const label = element("label");
        label.className = "inv-inset-label";
        label.append(element("span", "JSON path"));
        const path = element("input");
        path.required = true;
        path.spellcheck = false;
        path.placeholder = "$.customer.name";
        path.value = field.json_path ?? "";
        const help = element("small", "Read this value from JSON. The assistant can use only mapped JSON paths for this template.");
        help.id = "inv-json-help-" + index;
        path.setAttribute("aria-describedby", help.id);
        label.append(path);
        wrapper.append(label, help);
        const typeLabel = control(field, "json_type", "JSON type", jsonTypes);
        typeLabel.classList.add("inv-json-type");
        const type = typeLabel.querySelector("select");
        type.value = field.json_type ?? "any";
        type.disabled = !path.value;
        path.addEventListener("input", () => {
            type.disabled = !path.value.trim();
            if (type.disabled) {
                delete field.json_path;
                delete field.json_type;
                type.value = "any";
            } else {
                field.json_path = path.value.trim();
                field.json_type = type.value;
            }
            updateDraftState();
        });
        return [wrapper, typeLabel];
    }

    function appendSourceControls(controls, field, index) {
        const draw = () => {
            if (field.field_source === "metadata") controls.append(...jsonControls(field, index));
            else controls.append(control(field, "definition", "Description"), control(field, "labels", "Matching labels"));
        };
        const source = control(field, "field_source", "Source", sources, value => {
            // Keep each source's unsaved inputs, including legacy extraction comparisons, out of the other payload.
            const {definition, labels, json_path, json_type} = field;
            const previous = alternateSource.get(field);
            alternateSource.set(field, {definition, labels, json_path, json_type});
            if (value === "metadata") field.field_source = value;
            else delete field.field_source;
            Object.assign(field, previous ?? (value === "metadata"
                ? {definition:undefined, labels:undefined, json_path, json_type}
                : {labels:[], json_path:undefined, json_type:undefined}));
            while (source.nextElementSibling) source.nextElementSibling.remove();
            draw();
        });
        controls.append(source);
        draw();
        return source;
    }

    function fieldBadge(label, kind) {
        const select = label.control;
        const badge = element("span");
        badge.className = "inv-template-badge inv-field-" + kind;
        const update = () => {
            badge.dataset[kind] = select.value;
            badge.textContent = select.selectedOptions[0].textContent;
        };
        update();
        select.addEventListener("change", update);
        return badge;
    }

    function expandedFields() {
        return new Set(Array.from(id("inv-fields").querySelectorAll("details[open]"),
            group => draft.fields[group.dataset.field]));
    }

    function syncToggle(button, list, noun) {
        const allOpen = !list.querySelector("details:not([hidden]):not([open])");
        button.disabled = !list.querySelector("details:not([hidden])");
        const expanded = allOpen && !button.disabled;
        button.title = (expanded ? "Collapse all " : "Expand all ") + noun;
        button.setAttribute("aria-label", button.title);
        button.setAttribute("aria-expanded", String(expanded));
    }

    function bindToggle(button, noun) {
        const list = id(button.getAttribute("aria-controls"));
        const sync = () => syncToggle(button, list, noun);
        list.addEventListener("toggle", sync, true);
        button.addEventListener("click", () => {
            const open = !!list.querySelector("details:not([hidden]):not([open])");
            for (const group of list.querySelectorAll("details:not([hidden])")) group.open = open;
            sync();
        });
        sync();
    }

    async function openOnly(group) {
        const list = id("inv-fields");
        for (const other of list.querySelectorAll("details[open]")) {
            if (other !== group) other.open = false;
        }
        group.open = true;
        await finishExpansion(list);
        if (!group.isConnected || !group.open || list.querySelectorAll("details[open]").length !== 1) return;
        revealGroup(list, group);
    }

    async function finishExpansion(list) {
        const movement = list.getAnimations({subtree:true}).filter(animation => animation.transitionProperty === "grid-template-rows");
        if (movement.length) await Promise.allSettled(movement.map(animation => animation.finished));
    }

    function revealGroup(list, group) {
        const top = list.getBoundingClientRect().top + list.clientTop;
        const {top: fieldTop, bottom, height} = group.getBoundingClientRect();
        if (fieldTop < top || bottom > top + list.clientHeight) {
            const inset = Math.max(0, (list.clientHeight - height) / 2);
            list.scrollTop += fieldTop - top - inset;
        }
    }

    function confirmFieldRemoval(field, list) {
        const dialog = id("inv-field-delete");
        dialog.querySelector("[data-field-name]").textContent = field.label || "New field";
        dialog.querySelector("[data-confirm]").onclick = () => {
            dialog.close();
            const index = draft.fields.indexOf(field);
            if (index < 0) return;
            const expanded = expandedFields();
            draft.fields.splice(index, 1);
            updateDraftState();
            drawFields(expanded);
            const summaries = list.querySelectorAll("summary");
            (summaries[Math.min(index, summaries.length - 1)] || id("inv-add")).focus();
        };
        dialog.showModal();
    }

    function drawFields(openFields) {
        const parent = id("inv-fields");
        const groups = document.createDocumentFragment();
        if (!draft.fields.length) {
            groups.append(element("p", "Add a field to define what this template extracts."));
        }
        draft.fields.forEach((field, i) => {
            const row = element("div");
            row.className = "inv-template-field";
            const group = element("details");
            group.dataset.field = i;
            group.open = openFields.has(field);
            const heading = element("summary");
            const number = element("span", "#" + (i + 1));
            number.className = "inv-field-number";
            const title = element("span", field.label || "New field");
            const badges = element("span");
            badges.className = "inv-field-badges";
            heading.append(number, " ", title, " ", badges);
            heading.addEventListener("click", event => {
                if (group.open) return;
                event.preventDefault();
                openOnly(group);
            });
            const controls = element("div");
            controls.className = "inv-template-field-controls";
            const label = control(field, "label", "Field label");
            label.addEventListener("input", () => {
                title.textContent = field.label.trim() || "New field";
            });
            const applicabilityControl = control(field, "applicability", "Applicability", applicability);
            const actions = element("div");
            actions.className = "inv-template-field-actions";
            const remove = iconAction("remove", "Delete field " + (i + 1));
            remove.className = "t-Button inv-field-remove";
            remove.addEventListener("click", () => confirmFieldRemoval(field, parent));
            const edit = iconAction("edit", "Edit field " + (i + 1));
            edit.className = "t-Button inv-field-edit";
            edit.addEventListener("click", () => {
                openOnly(group);
                controls.querySelector("input").focus({preventScroll: true});
            });
            const save = iconAction("save", "Save template from field " + (i + 1));
            save.className = "t-Button t-Button--hot inv-field-save";
            save.disabled = saveUnavailable();
            act(save, saveDraft, saveUnavailable);
            actions.append(remove, edit, save);
            controls.append(label, control(field, "key", "Field key"),
                control(field, "type", "Type", types), applicabilityControl);
            const sourceControl = appendSourceControls(controls, field, i);
            badges.append(fieldBadge(applicabilityControl, "applicability"), " ", fieldBadge(sourceControl, "source"));
            const panel = element("div");
            panel.className = "inv-template-field-panel";
            const clip = element("div");
            clip.append(controls);
            panel.append(clip);
            group.append(heading, panel);
            row.append(group, actions);
            groups.append(row);
        });
        parent.replaceChildren(groups);
        syncToggle(id("inv-toggle-fields"), parent, "fields");
    }

    function drawTemplates(templates, emptyText = "No templates have been saved.", confirmDelete) {
        const rows = templates.map((template, i) => {
            const row = element("tr");
            cell(row, i + 1);
            cell(row, template.name);
            const type = element("span", template.direct_mode === "segments" ? "Document" : "Extract");
            type.className = "inv-template-badge";
            type.dataset.mode = template.direct_mode ?? "fields";
            cell(row).append(type);
            cell(row, template.prefix);
            cell(row, template.count);
            cell(row, "Active");
            const actions = cell(row);
            actions.className = "inv-template-actions-cell";
            const edit = iconAction("edit", "Edit fields for " + template.name, template.editUrl);
            const download = iconAction("download", "Download JSON for " + template.name);
            const remove = iconAction("remove", "Delete template " + template.name);
            act(download, async () => downloadDefinition(await fetchTemplate(template.id)));
            remove.setAttribute("aria-haspopup", "dialog");
            remove.addEventListener("click", () => confirmDelete(template));
            actions.append(edit, download, remove);
            return row;
        });
        if (!rows.length) {
            const row = element("tr");
            cell(row, emptyText).colSpan = 7;
            rows.push(row);
        }
        id("inv-template-list").replaceChildren(...rows);
        invoiceTableScroll(id("invoice-editor").querySelector(".inv-template-scroll"));
    }

    async function fetchTemplate(templateId) {
        const data = await apex.server.process("ABRIR", {x01:templateId}, {dataType:"json"});
        if (templateId === selectedId) selectedHash = data.hash;
        if (!data.definition) throw Error("The template is unavailable. Reload the list and try again.");
        return validate(JSON.parse(data.definition));
    }

    function act(target, fn, isDisabled = () => false) {
        (typeof target === "string" ? id(target) : target).addEventListener("click", async event => {
            const button = event.currentTarget;
            button.disabled = true;
            try { await fn(); }
            catch (e) { message(e.message || "The request failed. Check your session and try again.", true); }
            finally { button.disabled = isDisabled(); }
        });
    }

    function downloadDefinition(value) {
        const blob = new Blob([JSON.stringify(value, null, 2) + "\n"], {type:"application/json;charset=utf-8"});
        const link = element("a");
        link.download = value.name.replace(/[^\p{L}\p{N}_-]+/gu, "-") + ".json";
        link.href = URL.createObjectURL(blob);
        id("invoice-editor").append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 2000);
        message("Download ready.");
    }

    function startList() {
        const importButton = document.querySelector(".inv-template-import");
        const fileInput = id("inv-json-file");
        let createUrl;
        const dialog = id("inv-template-delete");
        const confirm = dialog.querySelector("[data-confirm]");
        const cancel = dialog.querySelector("[data-cancel]");
        const error = dialog.querySelector("[role=alert]");
        let deleteTarget;
        document.body.append(dialog);
        function confirmDelete(template) {
            deleteTarget = template;
            dialog.querySelector("[data-template-name]").textContent = template.name;
            error.textContent = "";
            dialog.showModal();
        }
        cancel.addEventListener("click", () => dialog.close());
        dialog.addEventListener("cancel", event => {
            if (confirm.disabled) event.preventDefault();
        });
        confirm.addEventListener("click", async () => {
            confirm.disabled = cancel.disabled = true;
            error.textContent = "";
            try {
                const reply = await apex.server.process("DELETE_TEMPLATE", {x01:deleteTarget.id}, {dataType:"json", timeout:20000, error() {}});
                if (!reply.removed) {
                    error.textContent = "The template has changed. Close this dialog and reload the list.";
                    return;
                }
                dialog.close();
                if (await load()) {
                    message("");
                    apex.message?.showPageSuccess?.("Template deleted.");
                }
                (document.querySelector(".inv-template-add") || importButton).focus();
            } catch {
                error.textContent = "The template could not be deleted. Reload the list before trying again.";
            } finally {
                confirm.disabled = cancel.disabled = false;
            }
        });
        async function load() {
            id("inv-template-list").setAttribute("aria-busy", "true");
            importButton.disabled = true;
            try {
                const data = await apex.server.process("ABRIR", {}, {dataType:"json"});
                drawTemplates(data.templates, undefined, confirmDelete);
                createUrl = data.createUrl;
                importButton.disabled = false;
                return true;
            } catch {
                drawTemplates([], "The saved templates could not be loaded.");
                message("Reload the page before editing saved templates.", true);
                return false;
            } finally {
                id("inv-template-list").removeAttribute("aria-busy");
            }
        }
        act(importButton, () => fileInput.click());
        fileInput.addEventListener("change", async () => {
            const file = fileInput.files[0];
            if (!file) return;
            importButton.disabled = true;
            try {
                if (file.size > 250000) throw Error("The JSON file exceeds 250 KB.");
                const definition = validate(JSON.parse((await file.text()).replace(/^\uFEFF/, "")));
                const token = crypto.randomUUID();
                sessionStorage.setItem(importKey(token), JSON.stringify(definition));
                apex.navigation.redirect(createUrl + "#import=" + token);
            } catch (error) {
                message(error instanceof SyntaxError ? "The file does not contain valid JSON." : error.message, true);
            } finally {
                fileInput.value = "";
                importButton.disabled = false;
            }
        });
        window.addEventListener("pageshow", event => {
            if (event.persisted) load();
        });
        return load();
    }

    function readImport() {
        const token = new URLSearchParams(location.hash.slice(1)).get("import");
        if (!token) return null;
        const key = importKey(token);
        const definition = sessionStorage.getItem(key);
        sessionStorage.removeItem(key);
        history.replaceState(history.state, "", location.pathname + location.search);
        if (!definition) throw Error("Import the JSON file again from Templates.");
        return validate(JSON.parse(definition));
    }

    function setSaving(active) {
        saving = active;
        syncSaveButtons();
    }

    async function saveDraft() {
        if (saveUnavailable()) return;
        const payload = JSON.stringify(validate({...draft, name:id("inv-name").value.trim()}));
        const updating = Boolean(selectedId);
        const snapshot = draftSnapshot();
        const chunks = Array.from(payload.matchAll(/[\s\S]{1,3000}/gu), match => match[0]);
        setSaving(true);
        message("Saving template…");
        try {
            const reply = await apex.server.process("GUARDAR", {x01:selectedId, x02:selectedHash, f01:chunks}, {dataType:"json"});
            if (!reply?.id || !reply.editUrl) throw Error("The template could not be saved.");
            selectedId = reply.id;
            selectedHash = reply.hash;
            savedSnapshot = snapshot;
            updateDraftState();
            history.replaceState(history.state, "", reply.editUrl);
            message(modified ? "You have newer unsaved changes." : "");
            apex.message?.showPageSuccess?.(updating ? "Template updated." : "Template saved.");
        } finally {
            setSaving(false);
        }
    }

    function fitFieldList() {
        const fields = id("inv-fields");
        const region = fields.closest(".t-Region");
        if (!region || typeof invoiceScrollSpace !== "function") return;
        const fit = () => fields.style.setProperty("--inv-fields-height", `max(4rem, ${invoiceScrollSpace(region, fields)}px)`);
        const observer = new ResizeObserver(fit);
        for (const target of [region.querySelector(".t-Region-header"), id("inv-message"),
            id("inv-template-detail").querySelector(".inv-template-name"), id("inv-mode-help"), fields.previousElementSibling,
            id("t_Footer")]) if (target) observer.observe(target);
        window.addEventListener("resize", fit);
        fit();
    }

    function bindTemplateBack() {
        const title = id("invoice-field-editor").closest(".t-Region")?.querySelector(".t-Region-title");
        if (!title || title.previousElementSibling?.matches(".inv-header-back")) return;
        const back = id("inv-template-back").content.firstElementChild.cloneNode(true);
        const dialog = id("inv-template-leave");
        title.before(back);

        function leave() {
            modified = false;
            apex.navigation.redirect(back.href, true);
        }

        back.addEventListener("click", event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            if (saving) return;
            if (modified) dialog.showModal();
            else leave();
        });
        dialog.querySelector("[data-cancel]").addEventListener("click", () => dialog.close());
        dialog.querySelector("[data-discard]").addEventListener("click", () => {
            dialog.close();
            leave();
        });
        act(dialog.querySelector("[data-save]"), async () => {
            dialog.close();
            await saveDraft();
            if (!modified) leave();
        }, saveUnavailable);
    }

    async function startDetail() {
        const save = document.querySelector(".inv-template-save");
        bindTemplateBack();
        const name = id("inv-name");
        selectedId = id("P11_TEMPLATE").value;
        save.disabled = true;
        id("inv-message").setAttribute("aria-busy", "true");
        try {
            const imported = !selectedId && readImport();
            draft = selectedId ? await fetchTemplate(selectedId) : imported || {name:"", fields:[]};
            name.value = draft.name;
            const mode = id("inv-direct-mode");
            mode.value = draft.direct_mode ?? "fields";
            function applyMode() {
                draft.direct_mode = mode.value;
                const segments = mode.value === "segments";
                id("inv-mode-help").textContent = segments
                    ? "Split direct PDFs into passages for Select AI RAG and the knowledge graph. Add fields only for ZIP processing."
                    : "Choose which fields to extract from documents and which to read from JSON metadata.";
            }
            applyMode();
            mode.addEventListener("change", () => {
                applyMode();
                updateDraftState();
            });
            savedSnapshot = imported ? null : draftSnapshot();
            updateDraftState();
            drawFields(new Set(draft.fields.slice(0, 1)));
            id("inv-template-detail").hidden = false;
            message(imported ? "Template imported. Review its fields before saving." : "");
        } catch (error) {
            message(error.message || "Open the template again from Templates.", true);
            return;
        } finally {
            id("inv-message").removeAttribute("aria-busy");
        }
        if (!selectedId) name.focus();
        fitFieldList();
        bindToggle(id("inv-toggle-fields"), "fields");
        name.addEventListener("input", updateDraftState);
        const deleteDialog = id("inv-field-delete");
        deleteDialog.querySelector("[data-cancel]").addEventListener("click", () => deleteDialog.close());
        window.addEventListener("beforeunload", event => {
            if (modified) {
                event.preventDefault();
                event.returnValue = "";
            }
        });
        act("inv-add", () => {
            if (draft.fields.length >= 100) throw Error("A template supports up to 100 fields.");
            const field = {label:"",key:"",type:"string",applicability:"optional",labels:[]};
            draft.fields.push(field);
            updateDraftState();
            drawFields(new Set([field]));
            id("inv-fields").lastElementChild.querySelector("input").focus();
        });
        act(save, saveDraft, saveUnavailable);
    }

    function start() {
        if (id("invoice-editor")) return startList();
        if (id("invoice-field-editor")) return startDetail();
    }

    const markdownTags = new Set("H1 H2 H3 H4 H5 H6 P UL OL LI STRONG EM CODE PRE BLOCKQUOTE BR HR DEL TABLE THEAD TBODY TR TH TD".split(" "));
    function appendMarkdown(source, target, token) {
        for (const node of source.childNodes) {
            if (node.nodeType === Node.TEXT_NODE) {
                const parts = token ? node.textContent.split(token) : [node.textContent];
                parts.forEach((part, index) => {
                    if (index) {
                        const tag = document.createElement("span");
                        tag.className = "inv-query-token";
                        tag.textContent = token;
                        target.append(tag);
                    }
                    target.append(part);
                });
            } else if (node.nodeType === Node.ELEMENT_NODE) {
                if (markdownTags.has(node.tagName)) {
                    const element = document.createElement(node.tagName.toLowerCase());
                    appendMarkdown(node, element, token);
                    target.append(element);
                } else {
                    target.append(node.textContent);
                }
            }
        }
    }

    function bindInstructionControls({preview, editButton, previewButton, instructions}, editInstructions, previewDraft) {
        editButton.addEventListener("click", editInstructions);
        preview.addEventListener("click", () => {
            if (window.getSelection().isCollapsed) editInstructions();
        });

        previewButton.addEventListener("click", previewDraft);
        instructions.addEventListener("keydown", event => {
            if (event.key !== "Escape" || event.isComposing) return;
            event.preventDefault();
            previewDraft();
        });

    }

    function fitFrame(frame, height) {
        const region = frame.closest(".t-Region") || frame;
        const sizeEditor = () => frame.style.setProperty(height, `${invoiceScrollSpace(region, frame)}px`);
        const editorSizeObserver = new ResizeObserver(sizeEditor);
        editorSizeObserver.observe(region);
        const footer = document.getElementById("t_Footer");
        if (footer) editorSizeObserver.observe(footer);
        window.addEventListener("resize", sizeEditor);
        sizeEditor();
    }

    function renderCheck(output, rows) {
        if (!Array.isArray(rows)) throw Error("Check unavailable");
        output.replaceChildren();
        if (!rows.length) {
            output.textContent = "No rows returned.";
            return;
        }
        const columns = Object.keys(rows[0]);
        if (rows.length === 1 && columns.length === 1) {
            output.append(element("span", columns[0]), element("strong", rows[0][columns[0]] ?? "NULL"));
            return;
        }
        const table = element("table");
        table.createCaption().textContent = rows.length > 50 ? "First 50 rows" : rows.length === 1 ? "1 row" : rows.length + " rows";
        const head = table.createTHead().insertRow();
        for (const key of columns) {
            const th = element("th", key);
            th.scope = "col";
            head.append(th);
        }
        const body = table.createTBody();
        for (const item of rows.slice(0, 50)) {
            const row = body.insertRow();
            for (const key of columns) cell(row, item[key] ?? "NULL");
        }
        output.append(table);
    }

    function guideCode(source, language) {
        const code = element("code");
        if (language && !["SQL", "PL/SQL", "Python"].includes(language)) {
            code.textContent = source;
            return code;
        }
        // Capture groups correspond to the five shared syntax colors below.
        const token = language === "Python"
            ? /(#.*)|('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")|(\b(?:\d+(?:\.\d+)?|True|False|None)\b)|(\b(?:and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b)|(\b[a-zA-Z_]\w*(?=\s*\())/g
            : /(--.*)|('(?:''|[^'])*')|(:[a-z]\w*|\b\d+\b)|(\b(?:as|and|begin|by|case|declare|desc|else|end|execute|fetch|first|for|from|grant|group|if|in|into|is|not|null|on|only|or|order|return|returning|rows|select|then|to|value|when|where|with)\b)|(\b\w+(?=\s*[.(]))/gi;
        const styles = ["comment", "string", "value", "keyword", "function"];
        for (const line of source.split("\n")) {
            const row = element("span");
            row.className = "inv-sql-line";
            let offset = 0;
            for (const match of line.matchAll(token)) {
                const span = element("span", match[0]);
                span.className = "inv-sql-" + styles[match.slice(1).findIndex(Boolean)];
                row.append(line.slice(offset, match.index), span);
                offset = match.index + match[0].length;
            }
            row.append(line.slice(offset));
            if (code.childNodes.length) code.append("\n");
            code.append(row);
        }
        return code;
    }

    function formatSql(steps, pre) {
        const source = pre.textContent;
        const block = element("div");
        block.className = "inv-check";
        const bar = element("div");
        bar.className = "inv-sql-toolbar";
        const copy = element("button", "Copy");
        copy.type = "button";
        copy.setAttribute("aria-live", "polite");
        copy.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(language === "Codex prompt" ? pre.textContent : source);
                copy.textContent = "Copied";
            } catch {
                copy.textContent = "Copy failed";
            }
            setTimeout(() => { copy.textContent = "Copy"; }, 2000);
        });
        const language = pre.dataset.language;
        bar.append(element("strong", language || (/\b(?:declare|begin)\b/i.test(source) ? "PL/SQL" : "SQL")), copy);
        pre.before(block);
        pre.replaceChildren(guideCode(source, language));
        pre.tabIndex = 0;
        pre.classList.add("inv-scroll-frame");
        if (pre.dataset.action) bar.append(id(pre.dataset.action));
        block.append(bar, pre);
        if (pre.dataset.check) bindCheck(steps, pre, bar);
    }

    function bindCheck(steps, pre, bar) {
        const title = pre.closest("details").querySelector("summary").textContent + " (" + pre.dataset.check + ")";
        const action = iconAction("run", "Run check: " + title);
        action.className = "t-Button t-Button--hot inv-check-run";
        action.title = "Run";
        const block = pre.parentElement;
        const output = element("div");
        output.id = "inv-result-" + pre.dataset.check;
        output.className = "inv-check-result inv-scroll-frame";
        output.tabIndex = 0;
        output.hidden = true;
        output.setAttribute("role", "region");
        output.setAttribute("aria-label", "Results: " + title);
        output.setAttribute("aria-live", "polite");
        action.setAttribute("aria-controls", output.id);
        bar.append(action);
        block.append(output);
        action.addEventListener("click", async () => {
            if (action.disabled) return;
            action.disabled = true;
            output.hidden = false;
            output.textContent = "Running…";
            try {
                const rows = await apex.server.process("RUN_GUIDE_CHECK", {x01:pre.dataset.check}, {timeout:30000, error() {}});
                renderCheck(output, rows);
            } catch {
                output.textContent = "Check unavailable. Verify your access and the database configuration.";
            } finally {
                action.disabled = false;
                output.scrollTo({top:0, left:0});
                if (block.closest("details").open) revealGroup(steps, output);
            }
        });
    }

    function rememberSteps(steps) {
        const groups = [...steps.querySelectorAll("details")];
        const key = "inv.steps." + steps.getAttribute("aria-labelledby");
        try {
            const saved = sessionStorage.getItem(key);
            if (saved?.length === groups.length) {
                groups.forEach((group, i) => { group.open = saved[i] === "1"; });
            }
        } catch { return; }
        steps.addEventListener("toggle", () => {
            try {
                if (!steps.hasAttribute("data-filtered")) sessionStorage.setItem(key, groups.map(group => Number(group.open)).join(""));
            } catch { /* The guide also works with storage blocked. */ }
        }, true);
    }

    function guideSearch(steps, toggle) {
        toggle.before(id("inv-guide-filter").content.cloneNode(true));
        const input = id("inv-guide-search");
        const empty = element("p", "No matching steps.");
        empty.setAttribute("role", "status");
        empty.hidden = true;
        steps.append(empty);
        let previous;
        function filter(query) {
            const groups = [...steps.querySelectorAll("details")];
            if (query && !previous) previous = new Set(groups.filter(group => group.open));
            steps.toggleAttribute("data-filtered", !!query);
            const pattern = window.invoiceSearch.pattern(query);
            for (const group of groups) {
                const targets = group.querySelectorAll("summary, p, pre");
                group.hidden = !!query && !Array.from(targets).some(node => node.textContent.search(pattern) >= 0);
                if (previous) group.open = query ? !group.hidden : previous.has(group);
                for (const target of targets) window.invoiceSearch.mark(target, group.hidden ? null : pattern);
            }
            if (!query) previous = null;
            syncToggle(toggle, steps, "steps");
            empty.hidden = !toggle.disabled;
            steps.scrollTop = 0;
        }
        window.invoiceSearch.bind(input, filter);
    }

    function queryGuide({search = true} = {}) {
        const steps = id("inv-query-steps");
        const toggle = id("inv-toggle-steps");
        rememberSteps(steps);
        bindToggle(toggle, "steps");
        for (const pre of steps.querySelectorAll("pre:not([id])")) formatSql(steps, pre);
        let selected;
        toggle.addEventListener("click", () => { selected = null; });
        steps.addEventListener("click", event => {
            const summary = event.target.closest("summary");
            if (summary) selected = summary.parentElement;
        });
        steps.addEventListener("toggle", async event => {
            const step = event.target;
            if (step !== selected || !step.open) return;
            await finishExpansion(steps);
            if (step === selected && step.open) revealGroup(steps, step);
        }, true);
        fitFrame(id("inv-query-layout"), "--inv-settings-height");
        if (search) guideSearch(steps, toggle);
    }

    function instructions(panel, processName, token) {
        const editor = panel.querySelector(".inv-query-editor");
        const instructions = editor.querySelector("textarea");
        const instructionCount = editor.querySelector(".inv-query-instructions-caption > span");
        const maxInstructions = Number(instructions.dataset.maxCharacters || instructions.maxLength);
        const editButton = editor.querySelector(".inv-query-edit");
        const previewButton = editor.querySelector(".inv-query-editor-heading button");
        const preview = editor.querySelector(".inv-query-markdown");
        let previewRequest = 0;

        function update(disabled) {
            const length = Array.from(instructions.value).length;
            instructionCount.textContent = length + " / " + maxInstructions;
            instructions.disabled = editButton.disabled = disabled;
            previewButton.disabled = disabled || length > maxInstructions;
            return length <= maxInstructions;
        }

        if (!panel.closest(".inv-select-layout")) fitFrame(preview.parentElement, "--inv-query-editor-height");

        function editInstructions() {
            if (editButton.disabled) return;
            previewRequest += 1;
            preview.removeAttribute("aria-busy");
            preview.hidden = true;
            editButton.hidden = true;
            instructions.hidden = false;
            previewButton.hidden = false;
            instructions.focus({preventScroll: true});
        }

        async function showPreview() {
            const request = ++previewRequest;
            if (!instructions.value.trim() && instructions.defaultValue) {
                instructions.value = instructions.defaultValue;
                update(instructions.disabled);
            }
            const markdown = instructions.value;
            instructions.hidden = true;
            previewButton.hidden = true;
            preview.hidden = false;
            editButton.hidden = false;
            preview.scrollTop = 0;
            if (!markdown.trim()) {
                preview.textContent = "No query instructions yet.";
                return;
            }
            preview.replaceChildren();
            preview.setAttribute("aria-busy", "true");
            try {
                const reply = await apex.server.process(processName, {x01: markdown}, {timeout: 20000, error() {}});
                if (request !== previewRequest) return;
                if (typeof reply?.html !== "string") throw new Error("Invalid Markdown preview");
                // Parse in an inert template and recreate only formatting elements, without attributes.
                const parsed = document.createElement("template");
                parsed.innerHTML = reply.html;
                const content = document.createDocumentFragment();
                appendMarkdown(parsed.content, content, token);
                preview.replaceChildren(content);
            } catch {
                if (request === previewRequest) preview.textContent = "The Markdown preview could not be loaded.";
            } finally {
                if (request === previewRequest) preview.removeAttribute("aria-busy");
            }
        }

        function previewDraft() {
            if (previewButton.disabled) return;
            showPreview();
            preview.focus({preventScroll: true});
        }

        bindInstructionControls({preview, editButton, previewButton, instructions}, editInstructions, previewDraft);
        return {update, showPreview, preview};
    }
    function confirmProfileDelete(profile, confirmChange, submit) {
        const assigned = profile.consumers || [];
        if (!profile.baseName || profile.name === profile.baseName) {
            confirmChange("Protected profile", "", profile.name + " is a base profile and cannot be deleted.", null, assigned);
            return;
        }
        if (assigned.length) {
            confirmChange("Profile in use", "", "Reassign the following components before deleting " + profile.name + ".", null, assigned);
            return;
        }
        const title = "Delete " + profile.name + "?";
        confirmChange(title, "Delete", "This permanently removes the unassigned profile from Oracle.", () =>
            submit({kind:"Profile", name:profile.name, version:profile.version, action:"delete", attributes:{}}));
    }

    function dialogAction(label, icon, action) {
        const button = element("button");
        button.type = "button";
        button.className = "t-Button t-Button--icon t-Button--noLabel";
        button.title = button.ariaLabel = label;
        button.setAttribute("aria-haspopup", "dialog");
        button.append(id(icon).content.cloneNode(true));
        button.onclick = action;
        return button;
    }

    async function showTurn(seq, run) {
        const dialog = id("agent-turn-dialog"), detail = id("agent-turn-detail");
        id("agent-turn-title").textContent = "Turn " + seq;
        const pending = element("p");
        pending.setAttribute("aria-busy", "true");
        detail.replaceChildren(pending);
        dialog.querySelector("button").onclick = () => dialog.close();
        dialog.onclose = () => {
            if (!dialog.open) detail.replaceChildren();
        };
        dialog.showModal();
        try {
            const {question, result} = await run("turn", seq);
            if (!pending.isConnected || !dialog.open) return;
            if (!result || typeof question !== "string") {
                pending.textContent = "This turn is no longer available in your chat history.";
                return;
            }
            const answer = element("div");
            answer.className = "inv-query-answer";
            invoiceRenderReply(answer, result, question);
            detail.replaceChildren(element("h4", "Question"), element("p", question), element("h4", "Answer"), answer);
            answer.querySelectorAll(".inv-query-results").forEach(invoiceTableScroll);
        } catch {
            pending.textContent = "Could not load this turn. Close and try again.";
        } finally {
            pending.removeAttribute("aria-busy");
        }
    }

    function showRuns(data, run) {
        const frame = id("agent-runs"), more = id("agent-runs-more");
        const body = element("tbody");
        frame.querySelector("tbody").replaceWith(body);
        frame.hidden = !data.length;
        frame.scrollTop = 0;
        let before;
        function appendPage(page) {
            for (const turn of page.slice(0, 50)) {
                const row = body.insertRow();
                const seq = turn.TURN_SEQ;
                row.insertCell().textContent = seq;
                row.insertCell().textContent = turn.ROUTE;
                const label = turn.STATUS === "sources" ? "Answered" : turn.STATUS === "unclear" ? "Unclear" : turn.STATUS;
                const tag = element("span", label || "—");
                tag.className = "inv-history-status";
                tag.dataset.state = (turn.STATUS || "").toUpperCase();
                row.insertCell().append(tag);
                row.insertCell().textContent = turn.ELAPSED_MS ?? "—";
                const cell = row.insertCell();
                if (turn.CAN_VIEW === "Y") {
                    cell.append(dialogAction("View question and answer for turn " + seq, "inv-profile-view-icon", () => showTurn(seq, run)));
                } else cell.textContent = "Private";
                before = seq;
            }
            more.hidden = page.length <= 50;
            more.disabled = false;
            more.textContent = "Load more";
            invoiceTableScroll(frame);
        }
        more.onclick = async () => {
            more.disabled = true;
            try {
                const page = await run("runs", before);
                if (body.isConnected) appendPage(page);
            } catch {
                if (!body.isConnected) return;
                more.textContent = "Retry loading more";
                more.disabled = false;
            }
        };
        appendPage(data);
    }

    function profileTable(profiles, edit, remove) {
        const body = id("inv-profile-list");
        invoiceTableScroll(body.closest(".inv-ai-table"));
        body.replaceChildren();
        for (const p of profiles) {
            const row = body.insertRow();
            for (const value of [p.name, p.model]) row.insertCell().textContent = value || "—";
            const status = element("span", p.state ? p.state[0] + p.state.slice(1).toLowerCase() : "—");
            status.className = "inv-history-status";
            status.dataset.state = p.state;
            row.insertCell().append(status);
            const actions = row.insertCell();
            if (p.purpose && ["ENABLED", "DISABLED"].includes(p.state)) {
                actions.append(dialogAction("Edit Profile " + p.name, "inv-profile-edit-icon", () => edit(p)),
                    dialogAction("Delete Profile " + p.name, "inv-icon-remove", () => remove(p)));
            } else {
                actions.append(dialogAction("View Profile " + p.name, "inv-profile-view-icon", () => edit(p, true)));
            }
        }
    }

    function fillProfile(current, viewing, name, base, model) {
        id("inv-profile-title").textContent = viewing ? "View Profile" : current ? "Edit Profile" : "Add Profile";
        id("inv-profile-cancel").textContent = viewing ? "Close" : "Cancel";
        id("inv-profile-state").hidden = !viewing;
        id("inv-profile-state").textContent = viewing ? "Read only · " + current.state : "";
        name.readOnly = !!current;
        name.value = current?.name || "";
        base.parentElement.hidden = !!current;
        base.selectedIndex = 0;
        model.value = current?.model || model.options[0]?.value || "";
        model.parentElement.hidden = viewing && !current.model;
        model.disabled = viewing;
    }

    function profileSql(profile, model, state) {
        const literal = text => "'" + text.replaceAll("'", "''").replaceAll("&", "' || chr(38) || '") + "'";
        const name = literal(profile.name);
        const query = `select ${literal(model)} as selected_model,
  dbms_cloud_ai.get_definition(
  object_type => 'PROFILE',
  object_name => ${name}
) as profile_definition
from dual;`;
        if (state !== profile.state) {
            const action = state === "ENABLED" ? "enable_profile" : "disable_profile";
            return query + `\n\n-- Pending status change\nbegin\n  dbms_cloud_ai.${action}(profile_name => ${name});\nend;\n/`;
        }
        if (model === profile.model) return query;
        return query + `

-- Pending model change
begin
  dbms_cloud_ai.set_attribute(
    profile_name => ${name},
    attribute_name => 'model',
    attribute_value => ${literal(model)}
  );
end;
/`;
    }

    function bindProfileReview(dialog, model, status) {
        const sql = id("inv-profile-sql"), review = id("inv-profile-review");
        const fields = id("inv-profile-fields"), cancel = id("inv-profile-cancel");
        let profile;
        function show(open) {
            fields.hidden = open;
            review.hidden = !open;
            sql.hidden = open || !profile;
            id("inv-profile-save").hidden = open || !id("inv-profile-state").hidden;
            review.replaceChildren();
            if (!open) return;
            const pre = element("pre", profileSql(profile, model.value, status.value));
            review.append(pre);
            formatSql(review, pre);
            cancel.focus();
        }
        sql.onclick = () => show(true);
        cancel.onclick = () => {
            if (review.hidden) return dialog.close();
            show(false);
            sql.focus();
        };
        return current => {
            profile = current;
            show(false);
        };
    }

    function confirmProfileStatus(profile, status, confirmChange, submit) {
        const disable = status === "DISABLED";
        const label = disable ? "Disable" : "Enable";
        const message = disable
            ? "Assignments will be kept. Teams that depend on this profile will be unavailable until it is enabled again."
            : "Existing assignments will be kept. Teams can use this profile again if all other requirements are met.";
        confirmChange(label + " " + profile.name + "?", label, message, () =>
            submit({kind:"Profile", name:profile.name, version:profile.version,
                action:disable ? "disable" : "enable", attributes:{}}), profile.consumers || []);
    }

    function bindProfileClose(dialog, values, confirmChange) {
        const original = values();
        dialog.oncancel = event => {
            if (dialog.inert || values() !== original) event.preventDefault();
        };
        id("inv-profile-dismiss").onclick = () => {
            if (values() === original) dialog.close();
            else confirmChange("Discard changes?", "Discard", "Your unsaved changes will be lost.", () => dialog.close());
        };
    }

    function validateProfileEdit(current, status, model, save) {
        const switching = status.value !== current.state;
        const changed = model.value !== current.model;
        // Avoid partially applying a combined model and status change.
        status.disabled = changed;
        model.disabled = !current.purpose || switching || current.state !== "ENABLED";
        save.disabled = !switching && (!changed || model.disabled || !model.value);
    }

    function saveProfileChanges(current, name, model, base, status, confirmChange, submit) {
        if (current && current.state !== status) return confirmProfileStatus(current, status, confirmChange, submit);
        const request = {kind:"Profile", name:current?.name || name, version:current?.version,
            attributes:{purpose:current?.purpose || base, model}};
        const apply = () => submit(request);
        if (current?.consumers?.length) confirmChange("Change shared model?", "Save",
            current.name + " will use " + model + " for " + current.consumers.join(", ") + ".", apply);
        else apply();
    }

    function profilePanel({run, refresh, confirmChange, normalize}) {
        const dialog = id("inv-profile-dialog"), error = id("inv-profile-error");
        const name = id("inv-profile-name"), save = id("inv-profile-save");
        const base = id("inv-profile-base"), model = id("inv-profile-model");
        const submit = request => submitProfile(request, dialog, error, run, refresh);
        const status = id("inv-profile-status");
        const resetSql = bindProfileReview(dialog, model, status);
        let profiles = [], current;
        function validate() {
            const duplicate = !current && profiles.some(p => p.name === name.value);
            error.textContent = duplicate ? "Choose a different profile name." : "";
            if (!current) {
                save.disabled = !model.value || !name.value || duplicate;
                return;
            }
            validateProfileEdit(current, status, model, save);
        }
        function edit(profile, viewing = false) {
            current = profile;
            fillProfile(current, viewing, name, base, model);
            status.parentElement.hidden = viewing || !current;
            status.disabled = false;
            status.value = current?.state || "ENABLED";
            resetSql(viewing ? null : profile);
            validate();
            bindProfileClose(dialog, () => [name.value, base.value, model.value, status.value].join("/"), confirmChange);
            dialog.showModal();
            (model.disabled && !viewing ? status : current && !viewing ? model : name).focus();
        }
        name.oninput = e => {
            if (!e.isComposing) name.value = normalize(name.value);
            validate();
        };
        id("inv-profile-new").onclick = () => edit(null);
        const listError = id("inv-profile-list-error");
        function remove(profile) {
            listError.textContent = "";
            confirmProfileDelete(profile, confirmChange, request =>
                submitProfile(request, id("inv-profile-list"), listError, run, refresh));
        }
        status.onchange = validate;
        model.onchange = validate;
        save.onclick = () => saveProfileChanges(current, name.value, model.value, base.value, status.value, confirmChange, submit);
        return (info, visible) => {
            // Names are unique across the entire Oracle registry, including hidden profiles.
            profiles = info.profiles || [];
            listError.textContent = "";
            profileTable(visible, edit, remove);
            profileChoices(visible, info.models || [], model, base);
        };
    }

    function profileChoices(profiles, models, model, base) {
        model.replaceChildren(...models.map(m => new Option(m, m)));
        const templates = profiles.filter(p => p.name === p.baseName && p.purpose && p.state === "ENABLED");
        base.replaceChildren(...templates.map(p => new Option(p.name, p.purpose)));
        id("inv-profile-new").disabled = !model.options.length || !templates.length;
    }

    async function submitProfile(request, target, error, run, refresh) {
        if (target.inert) return;
        target.inert = true;
        try {
            const reply = await run("apply", JSON.stringify(request));
            if (!reply.ok) {
                error.textContent = reply.message || "Refresh the profiles before retrying.";
                return;
            }
            target.close?.();
            await refresh();
        } catch {
            error.textContent = "Could not confirm the change. Refresh the profiles before retrying.";
        } finally {
            target.inert = false;
        }
    }
    function showUsage(consumers) {
        const usage = id("agent-usage"), list = usage.querySelector("ul");
        list.replaceChildren();
        usage.hidden = !consumers.length;
        for (const consumer of consumers) {
            const row = element("li");
            const [kind, name] = consumer.split(" · ", 2);
            if (name) {
                row.dataset.kind = kind;
                const tag = element("span", kind);
                tag.className = "node-tag";
                row.append(tag);
            }
            row.append(element("span", name || consumer));
            list.append(row);
        }
    }

    function confirmChange(title, label, text, action, consumers = []) {
        const box = id("agent-unassign");
        const yes = box.querySelector("[data-confirm]"), cancel = box.querySelector("[data-cancel]");
        box.querySelector("h3").textContent = title;
        box.querySelector("p").textContent = text;
        showUsage(consumers);
        cancel.onclick = () => box.close();
        cancel.textContent = action ? "Cancel" : "Close";
        yes.hidden = yes.disabled = !action;
        yes.textContent = label;
        yes.onclick = () => { box.close(); action?.(); };
        box.showModal();
    }

    function guardChanges(modal, save, changed) {
        modal.querySelector("#agent-close").onclick = () => {
            if (!changed()) modal.close();
            else confirmChange("Discard changes?", "Discard", "Your unsaved changes will be lost.", () => modal.close());
        };
        modal.oncancel = e => {
            if (save.disabled || changed()) e.preventDefault();
        };
    }

    function shareTeam(team, run, fields) {
        fields.append(id("agent-share-template").content.cloneNode(true));
        const group = id("agent-share-group"), help = id("agent-share-help");
        let version, previous;
        async function load() {
            try {
                const access = await run("team_access", team);
                if (!group.isConnected) return;
                previous = access.groupId || "";
                group.replaceChildren(new Option("Not shared", ""));
                for (const item of access.groups) group.add(new Option(item.name, item.id));
                group.value = previous;
                if (group.selectedIndex < 0) throw Error();
                version = access.version;
                group.disabled = !access.groups.length;
                if (group.disabled) help.textContent = "Create a group in Users to share this team.";
                else if (access.eligible !== "Y") {
                    for (const option of group.options) option.disabled = !!option.value && option.value !== previous;
                    group.disabled = !previous;
                    help.textContent = "This team is unavailable. You can only stop sharing it.";
                }
            } catch {
                help.textContent = "Could not load groups. Reopen Edit Team to retry.";
            }
        }
        load();
        return {
            changed: () => !!version && previous !== group.value,
            async save() {
                const groupId = group.value || null;
                try {
                    const result = await run("share_team", JSON.stringify({team, groupId, version}));
                    return result.ok ? "" : result.message || "Could not save group access.";
                } catch {
                    return "Could not confirm group access. Reopen Edit Team to check.";
                }
            }
        };
    }

    function profileOptions(control, list, purpose, selected) {
        if (control.dataset.purpose === purpose) return;
        control.dataset.purpose = purpose;
        control.replaceChildren();
        for (const p of list) {
            const allowed = p.purpose === purpose && p.state === "ENABLED";
            const opt = new Option(p.name + (allowed ? "" : " · " + (p.state === "ENABLED" ? "Not compatible" : p.state)), p.name);
            opt.disabled = !allowed;
            control.add(opt);
            if (allowed && p.name === selected) opt.selected = true;
        }
    }
    function componentSql(item, request, attributes, lookup) {
      const literal = text => "'" + text.replaceAll("'", "''") + "'";
      const attrs = attributes(item);
      if (item.version && item.type && lookup(item.id).type !== item.type) {
        const body = JSON.stringify(request, null, 2).replaceAll("&", "\\u0026");
        return "begin\n  inv_data.inv_ai_console.apply_component(" + literal(body) + ");\nend;\n/";
      }
      if (item.version && attrs.tool_params) attrs.tool_params = JSON.stringify(attrs.tool_params);
      const toggle = item.state && item.state !== (lookup(item.id)?.live ? lookup(item.id).state : "ENABLED")
        ? "\n  dbms_cloud_ai_agent." + (item.state === "ENABLED" ? "enable" : "disable") + "_tool(" + literal(item.name) + ");" : "";
      const json = JSON.stringify(attrs, null, 2).replaceAll("&", "\\u0026").replaceAll("\n", "\n    ");
      const args = [item.kind.toLowerCase() + "_name => " + literal(item.name), "attributes => " + literal(json)];
      if (item.version) return "begin\n  dbms_cloud_ai_agent.set_attributes(\n    object_name => " + literal(item.name) +
        ",\n    object_type => " + literal(item.kind.toLowerCase()) + ",\n    " + args[1] + "\n  );" + toggle + "\nend;\n/";
      if (item.description) args.push("description => " + literal(item.description.replace(/[\r\n]/g, " ")).replaceAll("&", "' || chr(38) || '"));
      return "begin\n  dbms_cloud_ai_agent.create_" + item.kind.toLowerCase() +
        "(\n    " + args.join(",\n    ") + "\n  );" + toggle + "\nend;\n/";
    }
    return {start, instructions, queryGuide, formatSql, renderCheck, componentSql, profilePanel, profileOptions,
        confirmChange, shareTeam, showRuns, guardChanges};
})();
