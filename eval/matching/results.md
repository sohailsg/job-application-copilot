# Matching evaluation

Embedding model `nomic-embed-text`, 48 labelled requirements over 14 profile lines, thresholds matched >= 0.75, partial >= 0.55.

Scope: similarity stage only. The LLM re-rank (can raise a gray-zone result one level) is not measured here. Labels are author-written on a synthetic persona; the set is small, so treat differences of a few points as noise.

| Metric | Embeddings (shipped) | Keyword baseline |
| --- | --- | --- |
| 3-class accuracy | 0.375 | 0.521 |
| Macro F1 | 0.392 | 0.464 |
| Covered vs gap, precision | 0.784 | 0.92 |
| Covered vs gap, recall | 0.967 | 0.767 |
| Evidence line is the right one (top 1, n=30) | 0.967 | 0.767 |
| Fit band agrees with gold (n=8 postings) | 0.375 | n/a |

## Per class (embeddings)

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| matched | 1.0 | 0.16 | 0.276 | 25 |
| partial | 0.121 | 0.8 | 0.211 | 5 |
| gap | 0.909 | 0.556 | 0.69 | 18 |

## Confusion (rows gold, columns predicted)

| gold \ pred | matched | partial | gap |
| --- | --- | --- | --- |
| matched | 4 | 21 | 0 |
| partial | 0 | 4 | 1 |
| gap | 0 | 8 | 10 |

## Fit band per posting

| Posting | Gold | Predicted |
| --- | --- | --- |
| P1 Data Analyst, retail | strong | poor |
| P2 Junior Machine Learning Engineer | partial | poor |
| P3 Senior Data Engineer | poor | poor |
| P4 BI Developer | partial | poor |
| P5 Research Assistant, statistics | strong | partial |
| P6 Healthcare Analyst | poor | poor |
| P7 Analytics Team Lead | poor | poor |
| P8 Full-stack Developer | poor | partial |

## Errors (similarity stage)

| Requirement | Gold | Predicted | Similarity |
| --- | --- | --- | --- |
| Proficiency in SQL | matched | partial | 0.629 |
| Experience building dashboards in a BI tool such as Tableau or Power BI | matched | partial | 0.727 |
| Experience with Python for data analysis | matched | partial | 0.605 |
| Experience running A/B tests | matched | partial | 0.684 |
| Strong communication skills with non-technical stakeholders | matched | partial | 0.666 |
| Experience with machine learning models such as regression or classification | matched | partial | 0.686 |
| Python programming | matched | partial | 0.666 |
| Familiarity with Git | matched | partial | 0.635 |
| 5+ years of professional data engineering experience | gap | partial | 0.664 |
| Experience building data pipelines or ETL | matched | partial | 0.718 |
| Strong SQL skills | matched | partial | 0.618 |
| Experience with Tableau | partial | gap | 0.495 |
| Advanced SQL | matched | partial | 0.646 |
| Advanced Excel skills | matched | partial | 0.591 |
| Ability to present insights to business stakeholders | matched | partial | 0.666 |
| Statistical modelling in R or Python | matched | partial | 0.629 |
| Experience analysing survey data | matched | partial | 0.627 |
| Creating charts with Python visualisation libraries | matched | partial | 0.634 |
| Teaching or tutoring experience | matched | partial | 0.698 |
| Typesetting reports in LaTeX | gap | partial | 0.597 |
| SQL for reporting | matched | partial | 0.732 |
| Time-series forecasting | gap | partial | 0.601 |
| Natural language processing | gap | partial | 0.566 |
| Experience leading or mentoring junior team members | matched | partial | 0.59 |
| Communicating results to executives and non-technical audiences | matched | partial | 0.7 |
| Project Management Professional (PMP) certification | gap | partial | 0.562 |
| Automating recurring reports | matched | partial | 0.603 |
| JavaScript and React | gap | partial | 0.555 |
| NoSQL databases such as MongoDB | gap | partial | 0.606 |
| Graphic design with Photoshop | gap | partial | 0.553 |

Threshold sweep (in-sample, not a recommendation): best accuracy 0.625 at matched >= 0.65, partial >= 0.6; shipped setting scores 0.375. Full grid in results.json.
