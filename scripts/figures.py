"""Create publication figures from the verified claim register and manuscript diagrams."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
claims = {row['id']: row['values'] for row in json.loads((ROOT / 'data/claims.json').read_bytes())}
BLUE = '#236489'
ORANGE = '#AE542C'
INK = '#172B3A'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'text.color':INK,'axes.labelcolor':INK,
                     'axes.titleweight':'bold','axes.spines.top':False,'axes.spines.right':False,
                     'axes.axisbelow':True,'grid.alpha':.24,'svg.hashsalt':'sois-research','pdf.fonttype':42})


def save(fig, filename):
    folder = ROOT / 'figures'
    for suffix in ('png','svg','pdf'):
        metadata = {'CreationDate':None,'ModDate':None} if suffix == 'pdf' else {'Date':None} if suffix == 'svg' else {}
        fig.savefig(folder / f'{filename}.{suffix}', dpi=240, bbox_inches='tight', facecolor='white', metadata=metadata)
    plt.close(fig)


def diagram(name, title, rows, caption):
    width = max(map(len,rows))
    fig, ax = plt.subplots(figsize=(9, 1.2 + 1.05*len(rows)))
    ax.set(xlim=(0,width),ylim=(0,len(rows))); ax.axis('off')
    for y, row in enumerate(reversed(rows)):
        offset = (width-len(row))/2
        for x, label in enumerate(row):
            ax.text(offset+x+.50,y+.50,label,ha='center',va='center',fontsize=9,
                    bbox=dict(boxstyle='round,pad=.45',fc='#EDF5F8',ec=BLUE,lw=1))
            if x:
                ax.annotate('',(offset+x+.12,y+.5),(offset+x-.12,y+.5),arrowprops={'arrowstyle':'->','color':INK})
    fig.suptitle(title,x=.08,ha='left',fontsize=15,fontweight='bold')
    fig.text(.08,.02,caption,fontsize=9)
    save(fig,name)


def interval(ax, labels, points, title, xlabel):
    for ypos,item in enumerate(points):
        center = item['mean']
        lower, higher = item['bootstrap_95']
        ax.errorbar(center,ypos,xerr=[[center-lower],[higher-center]],fmt='o',color=BLUE,capsize=4)
    ax.axvline(0,color=INK,lw=.8);ax.set_yticks(range(len(labels)),labels);ax.invert_yaxis()
    ax.set_title(title,loc='left',fontsize=11);ax.set_xlabel(xlabel);ax.grid(axis='x')


def cards(name, title, rows, caption, height):
    fig, ax = plt.subplots(figsize=(8, height))
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis('off')
    columns = len(rows[0])
    row_step = .72 / len(rows)
    column_step = .96 / columns
    for index, row in enumerate(rows):
        for col, (heading, label) in enumerate(row):
            x, y = .02 + col * column_step, .82 - (index + 1) * row_step
            box_height = row_step - .04
            ax.add_patch(FancyBboxPatch((x, y), column_step - .025, box_height,
                         boxstyle='round,pad=.006,rounding_size=.014',
                         facecolor='#EDF5F8', edgecolor=BLUE, linewidth=1))
            ax.text(x+.018, y+box_height*.70, heading, fontsize=10, fontweight='bold', color=BLUE, va='center')
            ax.text(x+.018, y+box_height*.33, label, fontsize=11, va='center')
    ax.text(.02, .93, title, fontsize=16, fontweight='bold')
    ax.text(.02, .025, caption, fontsize=10)
    save(fig, name)


def main():
    fig, ax = plt.subplots(figsize=(9,3.1),layout='constrained')
    ax.set(xlim=(0,10),ylim=(0,4));ax.axis('off')
    positions={'Observed examples':(1.4,2.5),'Classical search':(3.7,2.5),'Exact admission':(6.4,2.5),
               'Independent reference':(6.4,3.5),'Admitted library':(8.7,2.5),
               'Compact compiler':(8.7,1.5),'Destination check':(6.3,1.5),'Bounded runtime':(3.8,1.5)}
    edges=[('Observed examples','Classical search'),('Classical search','Exact admission'),
           ('Independent reference','Exact admission'),('Exact admission','Admitted library'),
           ('Admitted library','Compact compiler'),('Compact compiler','Destination check'),
           ('Destination check','Bounded runtime')]
    for a,b in edges:
        ax.annotate('',xy=positions[b],xytext=positions[a],
                    arrowprops={'arrowstyle':'->','color':BLUE,'shrinkA':31 if positions[a][1]==positions[b][1] else 12,
                                'shrinkB':33 if positions[a][1]==positions[b][1] else 12})
    for label,(x,y) in positions.items():
        ax.text(x,y,label,ha='center',va='center',fontsize=9,
                bbox=dict(boxstyle='round,pad=.38',fc='#EDF5F8',ec=BLUE,lw=1),zorder=4)
    ax.text(.25,.55,'The receiving authority checks its own behavioral obligation before activation.',fontsize=9)
    ax.text(.25,.20,'Placement and custody were studied separately in simulation.',fontsize=9)
    fig.suptitle('From candidate discovery to verified execution',x=.07,ha='left',fontsize=15,fontweight='bold')
    save(fig,'architecture')
    cards('progression', 'Research sequence',
          [[('001','Composition'), ('002','Custody'), ('003','Caching'), ('004','Adaptation')],
           [('005','Local timing'), ('006','Representation'), ('007','Transfer'), ('008','Retention')],
           [('009','Placement'), ('010','Family transfer'), ('011','Proof reuse'), ('012','Blind search')]],
          'The twelve experiments informed the subsequent frozen-catalogue replication.', 4)
    fig, ax = plt.subplots(1,2,figsize=(9,2.8),layout='constrained')
    interval(ax[0],['Continuous'],[claims['005c']],'Legacy projection','Paired change in modeled credits (%)')
    interval(ax[1],['Continuous'],[claims['005b']],'Measured local execution','Paired change in elapsed time (ns/request)')
    fig.suptitle('Adaptation versus fixed roles · idle, cached, 512 requests per phase',fontweight='bold')
    save(fig,'adaptation')
    fig, ax = plt.subplots(1,3,figsize=(9,3.1),layout='constrained')
    values=claims['006a']
    for subplot,(field,title,unit,scale) in zip(ax,[('wire_bytes','Serialized size','Bytes',1),('actual_median','Warm execution','µs/request',1e3),('activate_ns','Activation','µs',1e3)]):
        subplot.bar(['Raw reference','Packed'],[v[field]/scale for v in values.values()],color=[BLUE,ORANGE])
        subplot.set_title(title,loc='left');subplot.set_ylabel(unit);subplot.grid(axis='y')
    fig.suptitle('Experiment 006 · dense workload, idle host',fontweight='bold');save(fig,'representation')
    fig, ax = plt.subplots(figsize=(8,3.1),layout='constrained')
    interval(ax,['006 · Candidate evaluations','006 · Search wall time','007 · Candidate evaluations','007 · Acquisition wall time'],
             [claims[k]['percent'] for k in ('006b','006c','007b','007c')],
             'Candidate effort and acquisition can move in opposite directions','Paired change versus each experiment’s control (%)')
    save(fig,'acquisition')
    fig, ax = plt.subplots(figsize=(8,3.1),layout='constrained')
    interval(ax,['008 · 12 episodes, mandatory destination','009 · 144 episodes, fast remote calls',
                 '012 · 120 episodes, ordinary link','Replication · 120 episodes, ordinary link'],
             [claims['008']['12'],claims['009']['rpc'],claims['012c'],claims['R4']],
             'Synthesis-enabled policies against conventional selection','Paired lifecycle change (%) · local timings plus modeled link')
    save(fig,'lifecycle')
    fig, axes=plt.subplots(1,2,figsize=(8,3),sharey=True,layout='constrained')
    for ax,key,title in zip(axes,('012a','R1'),('Experiment 012','Frozen replication')):
        selected=[claims[key][a] for a in ('complete','structural')]
        bars=ax.bar(['Complete','Structural'],[row['solved']/row['cases']*100 for row in selected],color=[BLUE,ORANGE])
        ax.bar_label(bars,[f"{row['solved']}/{row['cases']}" for row in selected],padding=3)
        ax.set_title(title,loc='left');ax.set_ylim(0,58);ax.grid(axis='y')
    axes[0].set_ylabel('First encounters solved (%)'); save(fig,'transfer')
    diagram('admission','Correct artifact identity can coexist with incorrect behavior',
            [('Candidate bytes','Digest matches','Pinned control accepts'),('Same bytes','Independent obligation','Receiver rejects')],
            'Conceptual comparison. A digest checks the artifact bytes; the verifier checks a separate obligation.')
    cards('decision', 'Conditions for reopening the archived research',
          [[('Workload','Concrete, authorized workload'),
            ('Authority','Independent receiving party')],
           [('Contract','Checkable behavioral obligation'),
            ('Evaluation','Gain over matched control')]],
          'All four conditions are required. The research remains archived.', 3.2)


if __name__=='__main__':
    main()
