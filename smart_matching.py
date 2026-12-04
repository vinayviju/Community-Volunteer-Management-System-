DEFAULT_WEIGHTS = {
    'skill': 0.40,
    'experience': 0.25,
    'availability': 0.20,
    'verified_evidence': 0.15,
}


def _terms(value):
    return {
        part.strip().lower()
        for part in (value or '').replace(';', ',').replace('\n', ',').split(',')
        if part.strip()
    }


def availability_matches(availability, event_date):
    text = (availability or '').strip().lower()
    if not text or not event_date:
        return False
    if any(term in text for term in ('unavailable', 'not available', 'not free')):
        return False
    day = event_date.strftime('%A').lower()
    flexible = ('anytime', 'any day', 'flexible', 'daily', 'always')
    if any(term in text for term in flexible):
        return True
    if day in text:
        return True
    if day in ('saturday', 'sunday') and 'weekend' in text:
        return True
    return day not in ('saturday', 'sunday') and 'weekday' in text


def skill_matches(skills, required_skill):
    required = (required_skill or '').strip().lower()
    if not required:
        return True
    return any(
        required == offered or required in offered or offered in required
        for offered in _terms(skills)
    )


def score_volunteer(profile, event, attendance_total=0, attendance_present=0):
    required = _terms(event.required_skills)
    offered = _terms(profile.skills if profile else '')
    matched_skills = {
        needed for needed in required
        if any(needed == skill or needed in skill or skill in needed for skill in offered)
    }
    skill_score = 100.0 if not required else 100 * len(matched_skills) / len(required)

    is_available = availability_matches(profile.availability if profile else '', event.date)
    availability_score = 100.0 if is_available else 0.0
    experience_terms = _terms(profile.experience if profile else '')
    experience_score = (
        100.0 if experience_terms and (not required or any(
            required_term in ' '.join(experience_terms) for required_term in required
        )) else (50.0 if experience_terms else 0.0)
    )
    verified_total = max(0, int(attendance_total or 0))
    verified_present = min(verified_total, max(0, int(attendance_present or 0)))
    verified_evidence_score = (
        100.0 * verified_present / verified_total if verified_total else 0.0
    )
    components = {
        'skill': skill_score,
        'experience': experience_score,
        'availability': availability_score,
        'verified_evidence': verified_evidence_score,
    }
    score = round(
        min(100.0, max(0.0, sum(
            components[key] * DEFAULT_WEIGHTS[key] for key in components
        ))),
        2,
    )
    return {
        'score': score,
        'components': components,
        'weights': dict(DEFAULT_WEIGHTS),
        'available': is_available,
    }


def greedy_task_assignment(candidates, tasks):
    """Return one highest-ranked, schedule-compatible candidate per open task slot."""
    ranked = sorted(
        candidates,
        key=lambda item: (-item['score']['score'], item['user'].name.lower()),
    )
    used_ids = set()
    output = []
    for task in tasks:
        skill = (task.required_skill or '').strip().lower()
        slots = max(0, int(task.positions or 0))
        for _ in range(slots):
            eligible = [
                candidate for candidate in ranked
                if candidate['user'].id not in used_ids
                and candidate['score']['available']
                and skill_matches(
                    candidate['profile'].skills if candidate['profile'] else '',
                    skill,
                )
            ]
            if not eligible:
                output.append({'task': task, 'candidate': None})
                continue
            selected = eligible[0]
            used_ids.add(selected['user'].id)
            output.append({'task': task, 'candidate': selected})
    return output
