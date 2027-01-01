(() => {
  const main = document.querySelector('main.wrap');
  if (!main) return;

  const crumbs = main.querySelector('.crumb');
  const badge = main.querySelector('.badge');
  const title = main.querySelector('h1');
  const subtitle = main.querySelector('.sub');
  const hero = main.querySelector('img.hero');
  const thumbs = main.querySelector('.thumbs');
  const facts = main.querySelector('.grid');
  const amenities = main.querySelector('.club');
  const actions = main.querySelector('.actions');
  const relatedGrid = main.querySelector('.sibs');
  const schemaScript = document.querySelector('script[type="application/ld+json"]');

  if (!crumbs || !badge || !title || !subtitle || !hero || !facts || !relatedGrid) return;

  let schema = null;
  if (schemaScript) {
    try {
      schema = JSON.parse(schemaScript.textContent);
    } catch (error) {
      console.error('Unable to read project details for the brochure layout.', error);
    }
  }
  const graph = Array.isArray(schema?.['@graph']) ? schema['@graph'] : [];
  const projectSchema = graph.find(item => item['@type'] === 'ApartmentComplex');
  const faqSchema = graph.find(item => item['@type'] === 'FAQPage');
  const overviewText = projectSchema?.description || '';

  const cover = document.createElement('section');
  cover.className = 'premium-cover';
  const media = document.createElement('div');
  media.className = 'premium-cover-media';
  media.append(hero);
  const hideUnavailableImage = image => {
    image.addEventListener('error', () => {
      image.classList.add('premium-image-unavailable');
      if (image === hero) media.classList.add('premium-cover-media-unavailable');
    }, { once: true });
    if (image.complete && !image.naturalWidth) {
      image.classList.add('premium-image-unavailable');
      if (image === hero) media.classList.add('premium-cover-media-unavailable');
    }
  };
  hideUnavailableImage(hero);
  if (thumbs) media.append(thumbs);
  thumbs?.querySelectorAll('img').forEach(hideUnavailableImage);

  const copy = document.createElement('div');
  copy.className = 'premium-cover-copy';
  const kicker = document.createElement('p');
  kicker.className = 'premium-cover-kicker';
  kicker.textContent = 'The Way Prop India · Signature project';
  copy.append(kicker, badge, title, subtitle);
  cover.append(media, copy);
  crumbs.after(cover);

  const overview = document.createElement('section');
  overview.className = 'premium-project-overview';
  const overviewHeading = document.createElement('h2');
  overviewHeading.textContent = 'Project overview';
  const overviewCopy = document.createElement('p');
  overviewCopy.textContent = overviewText || subtitle.textContent.trim();
  overview.append(overviewHeading, overviewCopy);
  facts.before(overview);
  facts.classList.add('premium-project-facts');
  const factsHeading = document.createElement('h2');
  factsHeading.className = 'premium-facts-heading';
  factsHeading.textContent = 'Project details at a glance';
  facts.before(factsHeading);

  if (faqSchema?.mainEntity?.length) {
    const faqSection = document.createElement('section');
    faqSection.className = 'premium-faq';
    const faqHeading = document.createElement('h2');
    faqHeading.textContent = 'Project FAQs';
    const faqList = document.createElement('div');
    faqList.className = 'premium-faq-list';
    faqSchema.mainEntity.forEach(item => {
      const details = document.createElement('details');
      const question = document.createElement('summary');
      const answer = document.createElement('p');
      question.textContent = item.name || 'Project question';
      answer.textContent = item.acceptedAnswer?.text || '';
      details.append(question, answer);
      faqList.append(details);
    });
    faqSection.append(faqHeading, faqList);
    if (amenities) amenities.after(faqSection);
    else facts.after(faqSection);
  }

  const nav = document.querySelector('header .nav');
  if (nav) {
    const brand = nav.querySelector('.brand');
    if (brand) brand.setAttribute('aria-label', 'The Way Prop India home');
    const downloadButton = document.createElement('button');
    downloadButton.type = 'button';
    downloadButton.className = 'premium-download';
    downloadButton.textContent = 'Save brochure as PDF';
    downloadButton.addEventListener('click', () => window.print());
    nav.append(downloadButton);
  }

  if (actions) actions.classList.add('premium-project-actions');
  const relatedSection = relatedGrid.closest('section');
  if (!relatedSection) return;
  relatedSection.classList.add('premium-related');
  const relatedTitle = relatedSection.querySelector('h2');
  if (relatedTitle) relatedTitle.textContent = 'More premium homes to explore';
  const relatedDescription = document.createElement('p');
  relatedDescription.textContent = 'A curated selection of projects whose published price ranges reach ₹10 crore or above.';
  relatedTitle?.after(relatedDescription);
  relatedGrid.setAttribute('aria-live', 'polite');
  relatedGrid.replaceChildren();

  const normalizeCity = value => String(value || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const currentCity = normalizeCity(main.querySelector('.crumb a:nth-of-type(2)')?.textContent);
  const currentPath = new URL(window.location.href).pathname.replace(/\/+$/, '');

  function createRecommendation(card) {
    const sourceLink = card.querySelector('a[href]');
    const sourceUrl = sourceLink ? new URL(sourceLink.getAttribute('href'), window.location.origin) : null;
    const heading = card.querySelector('h3')?.textContent.trim();
    if (!sourceUrl || sourceUrl.origin !== window.location.origin || !heading) return null;

    const imageSource = card.querySelector('img')?.getAttribute('src');
    const copy = [...card.querySelectorAll('.p-5 p')].map(item => item.textContent.trim());
    const article = document.createElement('a');
    article.className = 'premium-related-card';
    article.href = sourceUrl.pathname;
    article.setAttribute('aria-label', `View ${heading} premium project details`);

    if (imageSource) {
      const image = document.createElement('img');
      image.src = imageSource;
      image.alt = card.querySelector('img')?.getAttribute('alt') || heading;
      image.loading = 'lazy';
      image.addEventListener('error', () => image.classList.add('premium-image-unavailable'), { once: true });
      article.append(image);
    }

    const cardCopy = document.createElement('span');
    cardCopy.className = 'premium-related-card-copy';
    const category = document.createElement('span');
    category.className = 'premium-related-card-label';
    category.textContent = card.dataset.city || 'Premium collection';
    const name = document.createElement('strong');
    name.textContent = heading;
    cardCopy.append(category, name);
    copy.forEach((text, index) => {
      if (!text) return;
      const line = document.createElement('span');
      line.textContent = text;
      if (index === 1) line.className = 'premium-related-price';
      cardCopy.append(line);
    });
    const linkText = document.createElement('span');
    linkText.className = 'premium-related-link';
    linkText.textContent = 'View premium project →';
    cardCopy.append(linkText);
    article.append(cardCopy);
    return { article, city: normalizeCity(card.dataset.city), path: sourceUrl.pathname.replace(/\/+$/, '') };
  }

  async function renderPremiumRecommendations() {
    const loading = document.createElement('p');
    loading.textContent = 'Loading premium project recommendations…';
    relatedGrid.append(loading);

    try {
      const response = await fetch('/premium.html');
      if (!response.ok) throw new Error(`Premium collection request failed with status ${response.status}.`);
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const recommendations = [...page.querySelectorAll('.premium-card')]
        .map(createRecommendation)
        .filter(item => item && item.path !== currentPath)
        .sort((left, right) => Number(right.city === currentCity) - Number(left.city === currentCity))
        .slice(0, 4);

      relatedGrid.replaceChildren();
      if (!recommendations.length) {
        relatedGrid.textContent = 'No other premium projects are available right now.';
        return;
      }
      recommendations.forEach(item => relatedGrid.append(item.article));
    } catch (error) {
      console.error('Unable to load premium project recommendations.', error);
      relatedGrid.replaceChildren();
      const message = document.createElement('p');
      message.textContent = 'Premium recommendations are temporarily unavailable.';
      const link = document.createElement('a');
      link.href = '/premium.html';
      link.textContent = 'Browse the premium collection →';
      link.className = 'premium-related-card-link';
      relatedGrid.append(message, link);
    }
  }

  renderPremiumRecommendations();
})();
