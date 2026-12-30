---
name: data-visualization
description: Create effective data visualizations with Python (matplotlib, seaborn, plotly). Use when building charts, choosing the right chart type for a dataset, creating publication-quality figures, or applying design principles like accessibility and color theory.
---

# Data Visualization Skill

Chart selection guidance, Python visualization code patterns, design principles, and accessibility considerations for creating effective data visualizations.

## Chart Selection Guide

### Choose by Data Relationship

- Trend over time: Line chart
- Comparison across categories: Vertical bar chart
- Ranking: Horizontal bar chart
- Part-to-whole composition: Stacked bar chart
- Composition over time: Stacked area chart
- Distribution: Histogram
- Correlation (2 variables): Scatter plot
- Correlation (many variables): Heatmap
- Geographic patterns: Choropleth map
- Flow / process: Sankey diagram
- Relationship network: Network graph
- Performance vs. target: Bullet chart
- Multiple KPIs at once: Small multiples

### When NOT to Use Certain Charts

- Pie charts: Avoid unless <6 categories
- 3D charts: Never
- Dual-axis charts: Use cautiously
- Stacked bar (many categories): Use small multiples instead
- Donut charts: Use for single KPI at most

## Python Visualization Code Patterns

### Setup and Style (STEM Publication)

```python
import matplotlib as mpl
import matplotlib.pyplot as plt

mpl.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Anthropic Serif Web Text"],
    "mathtext.fontset": "dejavuserif",
    "figure.figsize": (3.5, 2.16),
    "figure.dpi": 300,
    "font.size": 8,
    "axes.labelsize": 8,
    "axes.titlesize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "axes.linewidth": 0.6,
    "lines.linewidth": 1.0,
    "lines.markersize": 4,
    "lines.markeredgewidth": 0.6,
    "axes.prop_cycle": mpl.cycler(color=[
        "#0072B2", "#E69F00", "#009E73", "#D55E00",
        "#56B4E9", "#CC79A7", "#F0E442", "#000000"
    ]),
    "image.cmap": "viridis",
    "savefig.bbox": "standard",
    "constrained_layout": True,
})

PALETTE_CATEGORICAL = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#56B4E9", "#CC79A7", "#F0E442", "#000000"]
PALETTE_SEQUENTIAL = "viridis"
PALETTE_DIVERGING = "coolwarm"
```

### Line Chart

```python
fig, ax = plt.subplots(figsize=(3.5, 2.16))

for label, group in df.groupby('category'):
    ax.plot(group['date'], group['value'], label=label, linewidth=1.0)

ax.set_title('Metric Trend by Category', fontweight='bold')
ax.set_xlabel('Date')
ax.set_ylabel('Value')
ax.legend(loc='upper left', frameon=True, fontsize=7)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

fig.savefig('trend_chart.pdf')
fig.savefig('trend_chart.png', dpi=300)
```

### Bar Chart

```python
fig, ax = plt.subplots(figsize=(3.5, 2.16))

df_sorted = df.sort_values('metric', ascending=True)
bars = ax.barh(df_sorted['category'], df_sorted['metric'], color=PALETTE_CATEGORICAL[0])

for bar in bars:
    width = bar.get_width()
    ax.text(width + 0.5, bar.get_y() + bar.get_height()/2,
            f'{width:,.0f}', ha='left', va='center', fontsize=7)

ax.set_title('Metric by Category (Ranked)', fontweight='bold')
ax.set_xlabel('Metric Value')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

fig.savefig('bar_chart.pdf')
fig.savefig('bar_chart.png', dpi=300)
```

### Histogram

```python
fig, ax = plt.subplots(figsize=(3.5, 2.16))

ax.hist(df['value'], bins=30, color=PALETTE_CATEGORICAL[0], edgecolor='white', alpha=0.8)
mean_val = df['value'].mean()
median_val = df['value'].median()
ax.axvline(mean_val, color='red', linestyle='--', linewidth=1.0, label=f'Mean: {mean_val:,.1f}')
ax.axvline(median_val, color='green', linestyle='--', linewidth=1.0, label=f'Median: {median_val:,.1f}')

ax.set_title('Distribution of Values', fontweight='bold')
ax.set_xlabel('Value')
ax.set_ylabel('Frequency')
ax.legend(fontsize=7)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

fig.savefig('histogram.pdf')
fig.savefig('histogram.png', dpi=300)
```

### Heatmap

```python
fig, ax = plt.subplots(figsize=(3.5, 2.16))

pivot = df.pivot_table(index='row_dim', columns='col_dim', values='metric', aggfunc='sum')
sns.heatmap(pivot, annot=True, fmt=',.0f', cmap='viridis',
            linewidths=0.5, ax=ax, cbar_kws={'label': 'Metric Value'})

ax.set_title('Metric by Row Dimension and Column Dimension', fontweight='bold')
ax.set_xlabel('Column Dimension')
ax.set_ylabel('Row Dimension')

fig.savefig('heatmap.pdf')
fig.savefig('heatmap.png', dpi=300)
```

### Small Multiples

```python
categories = df['category'].unique()
n_cats = len(categories)
n_cols = min(3, n_cats)
n_rows = (n_cats + n_cols - 1) // n_cols

fig, axes = plt.subplots(n_rows, n_cols, figsize=(3.5*n_cols, 3.5*n_rows*0.618), sharex=True, sharey=True)
axes = axes.flatten() if n_cats > 1 else [axes]

for i, cat in enumerate(categories):
    ax = axes[i]
    subset = df[df['category'] == cat]
    ax.plot(subset['date'], subset['value'], color=PALETTE_CATEGORICAL[i % len(PALETTE_CATEGORICAL)], linewidth=1.0)
    ax.set_title(cat, fontsize=8)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)

for j in range(i+1, len(axes)):
    axes[j].set_visible(False)

fig.suptitle('Trends by Category', fontsize=8, fontweight='bold', y=1.02)

fig.savefig('small_multiples.pdf')
fig.savefig('small_multiples.png', dpi=300)
```

### Number Formatting Helpers

```python
def format_number(val, format_type='number'):
    if format_type == 'currency':
        if abs(val) >= 1e9: return f'${val/1e9:.1f}B'
        elif abs(val) >= 1e6: return f'${val/1e6:.1f}M'
        elif abs(val) >= 1e3: return f'${val/1e3:.1f}K'
        else: return f'${val:,.0f}'
    elif format_type == 'percent':
        return f'{val:.1f}%'
    elif format_type == 'number':
        if abs(val) >= 1e9: return f'{val/1e9:.1f}B'
        elif abs(val) >= 1e6: return f'{val/1e6:.1f}M'
        elif abs(val) >= 1e3: return f'{val/1e3:.1f}K'
        else: return f'{val:,.0f}'
    return str(val)

ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: format_number(x, 'currency')))
```

### Interactive Charts with Plotly

```python
import plotly.express as px

fig = px.line(df, x='date', y='value', color='category',
              title='Interactive Metric Trend')
fig.update_layout(hovermode='x unified')
fig.write_html('interactive_chart.html')
fig.show()
```

## Design Principles

### Color

- Use color purposefully: encode data, not decorate
- Sequential data: single-hue gradient (light to dark)
- Diverging data: two-hue gradient with neutral midpoint
- Categorical data: distinct hues, max 6-8
- Avoid red/green only (8% of men are red-green colorblind)

### Typography

- Title states the insight
- Subtitle adds context (date range, filters, data source)
- Axis labels readable: avoid 90-degree rotation
- Data labels on key points only

### Layout

- Reduce chart junk: remove unnecessary gridlines, borders, backgrounds
- Sort meaningfully: by value unless natural order exists
- Aspect ratio: 1:1 when x and y share units; golden ratio (~0.618) default; wide/short for time series
- Build figures at final printed size; do not scale up raster images later

### Accuracy

- Bar charts start at zero
- Line charts can have non-zero baselines when range of variation is meaningful
- Consistent scales across panels
- Show uncertainty: error bars, confidence intervals
- Label axes with units

## Accessibility Considerations

### Color Blindness

- Never rely on color alone to distinguish data series
- Add pattern fills, different line styles, or direct labels
- Test with colorblind simulator
- Use Okabe-Ito/Wong colorblind-safe palette

### General Accessibility

- Text size minimum 6pt for labels, 8pt for titles (never below 5pt)
- Sufficient contrast between data elements and background
- Avoid conveying information only through spatial position
- Consider printing: does the chart work in black and white?

### Accessibility Checklist

- Chart works without color
- Text readable at standard zoom level (minimum 6pt)
- Title describes the insight
- Axes labeled with units
- Legend clear and positioned without obscuring data
- Data source and date range noted
- Figure built at final printed size for target journal column width
- Vector export (PDF/EPS) used for line art; 300+ DPI raster only for photos/heatmaps

---

## Publication-Quality Settings for STEM Journals

| Setting | General Use | STEM Publication |
|---------|-------------|------------------|
| DPI | 150 | 300+ for raster, vector preferred |
| Font Size | 10-14 pt | 6-8 pt (never below 5 pt) |
| Font Family | Not specified | Serif (Anthropic Serif Web Text) |
| Figure Size | Generic (10, 6) | Journal-specific (Nature: 89mm, Science: 57mm) |
| Color Palette | seaborn palette | Okabe-Ito/Wong specific hex codes |
| File Format | PNG only | PDF/EPS vector preferred |
| Layout | tight_layout() | constrained_layout() for multi-panel |
| Aspect Ratio | Generic | 1:1 for comparable axes, golden ratio default |

### STEM Publication Settings Template

```python
import matplotlib as mpl
import matplotlib.pyplot as plt

mpl.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Anthropic Serif Web Text"],
    "mathtext.fontset": "dejavuserif",
    "figure.figsize": (3.5, 2.16),
    "figure.dpi": 300,
    "font.size": 8,
    "axes.labelsize": 8,
    "axes.titlesize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "axes.linewidth": 0.6,
    "lines.linewidth": 1.0,
    "lines.markersize": 4,
    "lines.markeredgewidth": 0.6,
    "axes.prop_cycle": mpl.cycler(color=[
        "#0072B2", "#E69F00", "#009E73", "#D55E00",
        "#56B4E9", "#CC79A7", "#F0E442", "#000000"
    ]),
    "image.cmap": "viridis",
    "savefig.bbox": "standard",
    "constrained_layout": True,
})
```

### Export Formats

```python
# Vector export (RECOMMENDED for line plots, scatter, bar charts)
fig.savefig("figure.pdf")
fig.savefig("figure.eps")

# Raster export (ONLY for photos, heatmaps, complex rasterized content)
fig.savefig("figure.png", dpi=300)
fig.savefig("figure.tiff", dpi=300, compression="tiff_lzw")
```

### Journal-Specific Dimensions (mm → inches)

```python
def fig_size_for_journal(journal, column_type, aspect=0.618):
    journal_specs = {
        "Nature": {1: 89, 2: 183},
        "Science": {1: 57, 2: 184},
        "PNAS": {1: 87, 2: 178},
    }
    width_mm = journal_specs[journal][column_type]
    width_in = width_mm / 25.4
    return (width_in, width_in * aspect)

# Nature single column
fig, ax = plt.subplots(figsize=fig_size_for_journal("Nature", 1))  # 3.50 × 2.16 in

# Science double column
fig, ax = plt.subplots(figsize=fig_size_for_journal("Science", 2))  # 7.24 × 4.45 in
```
