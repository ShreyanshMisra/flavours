/**
 * About Page
 *
 * Information about how the app works and tech stack.
 */

import { Link } from 'react-router-dom';
import './About.css';

export function About() {
  return (
    <div className="about-page">
      <header className="about-header">
        <h1>About</h1>
        <p>Learn how flavour pairing works and the technology behind this project</p>
      </header>

      <section className="about-section">
        <h2>How It Works</h2>
        <div className="how-it-works">
          <div className="concept">
            <h3>Flavour Compounds</h3>
            <p>
              Every ingredient contains molecules that contribute to its taste and aroma.
              These flavour compounds are the building blocks of how we perceive food.
            </p>
          </div>

          <div className="concept">
            <h3>Shared Chemistry</h3>
            <p>
              Ingredients that share key flavour compounds tend to pair well together,
              creating harmonious taste combinations that complement each other.
            </p>
          </div>

          <div className="concept">
            <h3>Knowledge Graph</h3>
            <p>
              Ingredients and compounds are nodes in a Neo4j graph, so pairings
              like <Link to="/compare?ing1=basil&ing2=lime">basil + lime</Link> or{' '}
              <Link to="/compare?ing1=lime&ing2=cardamom">lime + cardamom</Link> come with
              the molecules that explain them, and multi-hop questions (what{' '}
              <Link to="/discover?ids=basil,strawberry">bridges basil and strawberry</Link>?)
              are single graph queries.
            </p>
          </div>
        </div>
      </section>

      <section className="about-section">
        <h2>How the Score Works</h2>
        <div className="score-explainer">
          <p>
            FlavorDB records which volatile compounds occur in each ingredient, not
            how much of each, so pairings are scored on <em>which</em> compounds two
            ingredients share, weighted by how distinctive each compound is.
          </p>
          <p>
            A compound found in hundreds of ingredients (thiamine is in 624 of 935) says almost
            nothing about whether two foods taste alike. One found in a handful says a
            lot. Each compound is weighted by its inverse document frequency,{' '}
            <code>ln(935 / ingredients containing it)</code>, and two ingredients are
            compared by the cosine similarity of those weighted profiles.
          </p>
          <p>
            Pairings backed by little shared information, such as a few background
            compounds, are shrunk toward zero, and
            ingredients that FlavorDB gives an identical placeholder profile are never
            paired with each other. The result is a spread of scores from 10% to 95%,
            most between 21% and 32%, rather than a wall of ties at 100%. Each
            ingredient keeps its 50 strongest pairings.
          </p>
        </div>
      </section>

      <section className="about-section">
        <h2>Tech Stack</h2>
        <ul className="tech-list">
          <li>Neo4j graph database (Aura)</li>
          <li>FastAPI backend with an in-memory fallback</li>
          <li>React + Vite frontend</li>
          <li>D3.js force-directed graphs</li>
        </ul>
      </section>

      <section className="about-section">
        <h2>References</h2>
        <ul className="references-list">
          <li>
            <a href="https://cosylab.iiitd.edu.in/flavordb/" target="_blank" rel="noopener noreferrer">
              FlavorDB
            </a>
            {' '}(Garg et al., Nucleic Acids Research, 2018) - the data source: every
            ingredient, compound, odor descriptor and category comes from it
          </li>
          <li>
            <a href="https://www.nature.com/articles/srep00196" target="_blank" rel="noopener noreferrer">
              Ahn et al., "Flavor network and the principles of food pairing" (Scientific Reports, 2011)
            </a>
            {' '}- Foundational research on food pairing
          </li>
        </ul>
      </section>
    </div>
  );
}

export default About;
