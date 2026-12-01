/* The person behind Ayura AI. One place for the landing footer, the
 * Organization JSON-LD, and the /about page. */
export const FOUNDER = {
  name: 'Bhavya Verdia',
  website: 'https://bhavyaverdia.me',
  linkedin: 'https://www.linkedin.com/in/bhavyaverdia',
  github: 'https://github.com/Bhavya-Verdia',
}

/* Ayura AI's own public profiles, for the Organization's sameAs. */
export const AYURA_REPO = 'https://github.com/Bhavya-Verdia/Ayura-Ai'

export const ORG_ID = 'https://ayuraai.in/#organization'
export const FOUNDER_ID = 'https://ayuraai.in/about#founder'

/* The founder as ONE schema.org entity, with the same @id on the homepage and on
 * /about. Two differently-shaped Person blocks read to a search engine as two
 * people; one id, everywhere, is what ties "Bhavya Verdia" to Ayura AI in its
 * knowledge graph and in AI search answers. Add a profile to sameAs only if it
 * is his own account. */
export function founderPerson() {
  return {
    '@type': 'Person',
    '@id': FOUNDER_ID,
    name: FOUNDER.name,
    jobTitle: 'Founder',
    description: 'Founder of Ayura AI (ayuraai.in), an AI-powered Ayurvedic wellness platform. AI and analytics engineer from Udaipur, Rajasthan.',
    url: 'https://ayuraai.in/about',
    worksFor: { '@id': ORG_ID },
    homeLocation: { '@type': 'Place', name: 'Udaipur, Rajasthan, India' },
    alumniOf: { '@type': 'CollegeOrUniversity', name: 'MIT ADT University' },
    knowsAbout: ['Artificial intelligence', 'Ayurveda', 'Health technology'],
    sameAs: [FOUNDER.website, FOUNDER.linkedin, FOUNDER.github],
  }
}
