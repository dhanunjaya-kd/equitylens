import { palettes, setAppearance, styles, useAppearance, workspaces } from '../appearance'

function Choice({ group, value, selected, name, detail, children }) {
  return <label className="appearance-choice">
    <input type="radio" name={'appearance-' + group} value={value} checked={selected === value}
      onChange={() => setAppearance({ [group]: value })} />
    <span className="appearance-body">{children}<span><strong>{name}</strong><small>{detail}</small></span></span>
  </label>
}

export default function ThemeCentre() {
  const { workspace, style, palette } = useAppearance()
  const active = workspaces[workspace]
  return <section className="card appearance" aria-labelledby="appearance-title">
    <h3 id="appearance-title">Theme Centre</h3>
    <fieldset><legend>Style</legend><div className="appearance-styles">
      {Object.entries(styles).map(([id, [name, detail]]) =>
        <Choice key={id} group="style" value={id} selected={style} name={name} detail={detail} />)}
    </div></fieldset>
    <fieldset><legend>Theme</legend><div className="appearance-themes">
      {Object.entries(workspaces).map(([id, w]) =>
        <Choice key={id} group="workspace" value={id} selected={workspace} name={w.name} detail={w.mode === 'light' ? 'Light' : 'Dark'}>
          <span aria-hidden="true" className="appearance-preview" style={{ background: w.bg, borderColor: w.line }}>
            <i style={{ backgroundColor: w.card }} /><i style={{ backgroundColor: w.panel }} />
          </span>
        </Choice>)}
    </div></fieldset>
    <fieldset><legend>Chart colours</legend><div className="appearance-palettes">
      {Object.entries(palettes).map(([id, p]) =>
        <Choice key={id} group="palette" value={id} selected={palette} name={p.name} detail={p.detail}>
          <span className="appearance-swatches" aria-hidden="true">{[0, 2, 4].map(i =>
            <i key={i} style={{ background: 'linear-gradient(135deg,' + p[active.mode][i] + ' 50%,' + p[active.mode][i + 1] + ' 50%)' }} />)}</span>
        </Choice>)}
    </div></fieldset>
  </section>
}
