const isValidRegex = (pattern)=>{
    try {
        new RegExp(pattern);
    } catch  {
        return false;
    }
    return true;
};
const quantifierAt = (pattern, index)=>{
    const character = pattern[index];
    if ('*' === character) return {
        length: 1,
        min: 0,
        max: 1 / 0
    };
    if ('+' === character) return {
        length: 1,
        min: 1,
        max: 1 / 0
    };
    if ('?' === character) return {
        length: 1,
        min: 0,
        max: 1
    };
    if ('{' !== character) return null;
    const repetition = /^\{(\d+)(,(\d*))?\}/.exec(pattern.slice(index));
    if (!repetition) return null;
    const min = Number(repetition[1]);
    const max = repetition[2] ? '' === repetition[3] ? 1 / 0 : Number(repetition[3]) : min;
    return {
        length: repetition[0].length,
        min,
        max
    };
};
const newGroup = (flags)=>({
        atoms: [],
        variable: false,
        complex: false,
        flags
    });
const MODIFIER_GROUP_PREFIX = /^\(\?([ims]*)(?:-([ims]*))?:/;
const applyModifiers = (flags, added, removed)=>[
        'i',
        's'
    ].filter((flag)=>removed.indexOf(flag) < 0 && (flags + added).indexOf(flag) >= 0).join('');
const ESCAPED_CONTROL_CHARACTERS = {
    n: '\n',
    r: '\r',
    t: '\t',
    f: '\f',
    v: '\v'
};
const isRequiredLiteral = (atom)=>void 0 !== atom.literal && atom.min === atom.max && atom.min > 0;
const MAX_DELIMITER_CHECKS = 10000;
const spellings = (character, ignoreCase)=>ignoreCase ? [
        character,
        character.toUpperCase()
    ] : [
        character
    ];
const collectGroupFacts = (group, ignoreCase)=>{
    const facts = {
        delimiterPositions: Object.create(null),
        optionalLiterals: Object.create(null),
        literalsBySpelling: Object.create(null),
        nonLiteralSources: [],
        variableTermsBefore: [],
        variableTerms: 0
    };
    const seenSources = Object.create(null);
    group.atoms.forEach((atom, position)=>{
        facts.variableTermsBefore.push(facts.variableTerms);
        if (atom.max > atom.min) facts.variableTerms++;
        const literal = atom.literal;
        if (void 0 === literal) {
            if (!atom.zeroWidth && !seenSources[atom.source]) {
                seenSources[atom.source] = true;
                facts.nonLiteralSources.push(atom.source);
            }
            return;
        }
        if (isRequiredLiteral(atom)) (facts.delimiterPositions[literal] ||= []).push(position);
        else facts.optionalLiterals[literal] = true;
        spellings(literal, ignoreCase).forEach((spelling)=>{
            const owner = facts.literalsBySpelling[spelling];
            facts.literalsBySpelling[spelling] = void 0 === owner || owner === literal ? literal : null;
        });
    });
    return facts;
};
const compileAtomTests = (sources, flags)=>sources.map((source)=>{
        try {
            return new RegExp(`^(?:${source})$`, flags);
        } catch  {
            return /[^]/;
        }
    });
const isSoleMatchOf = (delimiter, facts, ignoreCase, atomTests)=>!facts.optionalLiterals[delimiter] && spellings(delimiter, ignoreCase).every((spelling)=>facts.literalsBySpelling[spelling] === delimiter) && !atomTests.some((atomTest)=>atomTest.test(delimiter));
const hasAtMostOneVariableTermPerSegment = (occurrences, facts)=>{
    const before = facts.variableTermsBefore;
    for(let i = 0; i < occurrences.length; i++){
        const end = i + 1 < occurrences.length ? before[occurrences[i + 1]] : facts.variableTerms + before[occurrences[0]];
        if (end - before[occurrences[i]] > 1) return false;
    }
    return true;
};
const isDelimiterSplit = (group)=>{
    if (group.complex) return false;
    const ignoreCase = group.flags.indexOf('i') >= 0;
    const facts = collectGroupFacts(group, ignoreCase);
    const delimiters = Object.keys(facts.delimiterPositions);
    if (0 === delimiters.length || facts.nonLiteralSources.length * delimiters.length > MAX_DELIMITER_CHECKS) return false;
    const atomTests = compileAtomTests(facts.nonLiteralSources, group.flags);
    return delimiters.some((delimiter)=>isSoleMatchOf(delimiter, facts, ignoreCase, atomTests) && hasAtMostOneVariableTermPerSegment(facts.delimiterPositions[delimiter], facts));
};
const hasNestedQuantifier = (pattern)=>{
    const groups = [
        newGroup('')
    ];
    let closedGroup;
    let lastAtom;
    let previousWasQuantifier = false;
    for(let index = 0; index < pattern.length; index++){
        const character = pattern[index];
        const justClosed = closedGroup;
        const atomBefore = lastAtom;
        const isLazyModifier = previousWasQuantifier && '?' === character;
        closedGroup = void 0;
        lastAtom = void 0;
        previousWasQuantifier = false;
        const current = groups[groups.length - 1];
        if (isLazyModifier) continue;
        const quantifier = justClosed || atomBefore ? quantifierAt(pattern, index) : null;
        if (quantifier) {
            if (justClosed && quantifier.max > 1 && justClosed.variable && !isDelimiterSplit(justClosed)) return true;
            if (atomBefore) {
                atomBefore.min *= quantifier.min;
                atomBefore.max *= quantifier.max;
            }
            current.variable ||= quantifier.max > quantifier.min;
            index += quantifier.length - 1;
            previousWasQuantifier = true;
            continue;
        }
        let atom;
        if ('\\' === character) {
            const escaped = pattern[index + 1] ?? '';
            index++;
            if (/[uxckpP0-9]/.test(escaped)) {
                current.complex = true;
                atom = {
                    source: '[^]',
                    min: 1,
                    max: 1
                };
            } else atom = 'b' === escaped || 'B' === escaped ? {
                source: '',
                zeroWidth: true,
                min: 1,
                max: 1
            } : /[dDwWsS]/.test(escaped) ? {
                source: `\\${escaped}`,
                min: 1,
                max: 1
            } : {
                source: `\\${escaped}`,
                literal: ESCAPED_CONTROL_CHARACTERS[escaped] ?? escaped,
                min: 1,
                max: 1
            };
        } else if ('[' === character) {
            const start = index;
            for(index++; index < pattern.length && ']' !== pattern[index]; index++)if ('\\' === pattern[index]) index++;
            atom = {
                source: pattern.slice(start, index + 1),
                min: 1,
                max: 1
            };
        } else if ('(' === character) {
            const group = newGroup(current.flags);
            if ('?' === pattern[index + 1]) {
                const rest = pattern.slice(index);
                const prefix = /^\(\?(?::|=|!|<=|<!|<[^>]*>)/.exec(rest);
                const modifiers = prefix ? null : MODIFIER_GROUP_PREFIX.exec(rest);
                if (prefix) {
                    index += prefix[0].length - 1;
                    group.complex = /^\(\?<?[=!]/.test(prefix[0]);
                } else if (modifiers) {
                    index += modifiers[0].length - 1;
                    group.complex = true;
                    group.flags = applyModifiers(current.flags, modifiers[1], modifiers[2] ?? '');
                } else {
                    index++;
                    group.complex = true;
                }
            }
            groups.push(group);
        } else if (')' === character) {
            if (groups.length > 1) {
                const group = groups.pop();
                const parent = groups[groups.length - 1];
                parent.variable ||= group.variable;
                parent.complex = true;
                closedGroup = group;
            }
        } else if ('|' === character) current.complex = true;
        else atom = '^' === character || '$' === character ? {
            source: '',
            zeroWidth: true,
            min: 1,
            max: 1
        } : '.' === character ? {
            source: '.',
            min: 1,
            max: 1
        } : {
            source: character,
            literal: character,
            min: 1,
            max: 1
        };
        if (atom) {
            current.atoms.push(atom);
            lastAtom = atom;
        }
    }
    return false;
};
const MAX_COMPILED_PATTERNS = 100;
const INVALID = 'invalid';
const UNSAFE = 'unsafe';
const compiledPatterns = new Map();
const warnedPatterns = new Set();
const warnRejectedPattern = (pattern)=>{
    try {
        let warn = "u" > typeof console ? console.warn : void 0;
        while('function' == typeof warn && '__rrweb_original__' in warn)warn = warn.__rrweb_original__;
        if ('function' == typeof warn) warn.call(console, '[PostHog]', `Ignoring regex "${pattern}": a repeated group containing repetition can stall matching, so filters using it never match.`);
    } catch  {}
};
const compilePattern = (pattern)=>{
    if ('string' != typeof pattern) return INVALID;
    const cached = compiledPatterns.get(pattern);
    if (void 0 !== cached) return cached;
    let compiled;
    try {
        compiled = new RegExp(pattern);
    } catch  {
        compiled = INVALID;
    }
    if (compiled !== INVALID && hasNestedQuantifier(pattern)) {
        compiled = UNSAFE;
        if (!warnedPatterns.has(pattern) && warnedPatterns.size < MAX_COMPILED_PATTERNS) {
            warnedPatterns.add(pattern);
            warnRejectedPattern(pattern);
        }
    }
    if (compiledPatterns.size >= MAX_COMPILED_PATTERNS) compiledPatterns.clear();
    compiledPatterns.set(pattern, compiled);
    return compiled;
};
const isUnsafePattern = (pattern)=>compilePattern(pattern) === UNSAFE;
const isMatchingRegex = (value, pattern)=>{
    const regex = compilePattern(pattern);
    if (regex === INVALID || regex === UNSAFE) return false;
    try {
        return regex.test(value);
    } catch  {
        return false;
    }
};
const toLowerCase = (value)=>value.toLowerCase();
const propertyComparisons = {
    exact: (targets, values)=>values.some((value)=>targets.some((target)=>value === target)),
    is_not: (targets, values)=>values.every((value)=>targets.every((target)=>value !== target)),
    regex: (targets, values)=>values.some((value)=>targets.some((target)=>isMatchingRegex(value, target))),
    not_regex: (targets, values)=>!targets.some(isUnsafePattern) && values.every((value)=>targets.every((target)=>!isMatchingRegex(value, target))),
    icontains: (targets, values)=>values.map(toLowerCase).some((value)=>targets.map(toLowerCase).some((target)=>value.includes(target))),
    not_icontains: (targets, values)=>values.map(toLowerCase).every((value)=>targets.map(toLowerCase).every((target)=>!value.includes(target))),
    gt: (targets, values)=>values.some((value)=>{
            const numValue = parseFloat(value);
            return !isNaN(numValue) && targets.some((target)=>numValue > parseFloat(target));
        }),
    lt: (targets, values)=>values.some((value)=>{
            const numValue = parseFloat(value);
            return !isNaN(numValue) && targets.some((target)=>numValue < parseFloat(target));
        })
};
function matchPropertyFilters(propertyFilters, eventProperties) {
    if (!propertyFilters) return true;
    return Object.entries(propertyFilters).every(([propertyName, filter])=>{
        const eventPropertyValue = eventProperties?.[propertyName];
        if (null == eventPropertyValue) return false;
        const comparisonFunction = propertyComparisons[filter.operator];
        if (!comparisonFunction) return false;
        return comparisonFunction(filter.values.map(String), [
            String(eventPropertyValue)
        ]);
    });
}
export { hasNestedQuantifier, isMatchingRegex, isValidRegex, matchPropertyFilters, propertyComparisons };
