"""Stage 4 development-only baseline evaluation. No test predictions are made."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.metrics import (average_precision_score, roc_auc_score, confusion_matrix,
    precision_recall_curve, brier_score_loss, log_loss)
try:
    from .stage3 import load_development, make_preprocessor, CONFIG_PATH, digest
    from .prepare_data import PREDICTORS, ROOT
except ImportError:
    from stage3 import load_development, make_preprocessor, CONFIG_PATH, digest
    from prepare_data import PREDICTORS, ROOT

FEATURES = {
    "dummy": [],
    "logistic": PREDICTORS,
    "logistic_balanced": PREDICTORS,
    "reduced_cdc_inspired": ["age_topcoded", "sex_nhanes", "bmi"],
}

def reduced_score(x):
    """Truncated age/sex/BMI score; NOT the full CDC questionnaire."""
    age = np.select([x.age_topcoded.ge(60), x.age_topcoded.ge(50), x.age_topcoded.ge(40)], [3,2,1], default=0)
    bmi = np.select([x.bmi.ge(40), x.bmi.ge(30), x.bmi.ge(25)], [3,2,1], default=0)
    return age + bmi + x.sex_nhanes.eq(1).to_numpy().astype(int)

def choose_threshold(y, scores, minimum_recall=.8):
    y, scores = np.asarray(y), np.asarray(scores, dtype=float)
    if set(np.unique(y)) != {0,1} or not np.isfinite(scores).all():
        raise ValueError("Threshold selection requires both labels and finite scores")
    precision, recall, thresholds = precision_recall_curve(y, scores)
    eligible = thresholds[recall[:-1] >= minimum_recall]
    if not len(eligible):
        raise ValueError("No threshold satisfies recall target")
    # Specificity cannot decrease as the cutoff increases. Highest eligible
    # cutoff therefore maximizes specificity and implements the tie break.
    return float(eligible.max())

def metrics(y, score, threshold, probability=True, weights=None):
    y, score = np.asarray(y), np.asarray(score)
    if not np.isfinite(score).all() or (probability and ((score<0)|(score>1)).any()):
        raise ValueError("Invalid prediction scores")
    tn,fp,fn,tp=confusion_matrix(y, score>=threshold, labels=[0,1], sample_weight=weights).ravel()
    precision=float(tp/(tp+fp)) if tp+fp else 0.
    recall=float(tp/(tp+fn)) if tp+fn else float("nan")
    return {"average_precision":float(average_precision_score(y,score,sample_weight=weights)),
        "roc_auc":float(roc_auc_score(y,score,sample_weight=weights)) if len(np.unique(y))==2 else float("nan"),
        "recall":recall,"precision":precision,"specificity":float(tn/(tn+fp)) if tn+fp else float("nan"),
        "f1":float(2*tp/(2*tp+fp+fn)) if 2*tp+fp+fn else 0.,
        "screen_positive_fraction":float(np.average(score>=threshold, weights=weights)),
        "tn":float(tn),"fp":float(fp),"fn":float(fn),"tp":float(tp),
        "brier":float(brier_score_loss(y,score,sample_weight=weights)) if probability else float("nan"),
        "log_loss":float(log_loss(y,score,labels=[0,1],sample_weight=weights)) if probability else float("nan")}

def run(output=None, bootstrap=1000):
    config=json.loads(CONFIG_PATH.read_text())
    dev,audit,_=load_development()
    out=Path(output or ROOT/"data/processed/m1/stage4")
    out.mkdir(parents=True,exist_ok=True)
    x,y=dev[PREDICTORS],dev.elevated_hba1c.to_numpy()
    models={"dummy":DummyClassifier(strategy="prior"),
        "logistic":Pipeline([("preprocess",make_preprocessor()),("model",LogisticRegression(C=1.,max_iter=2000,random_state=42))]),
        "logistic_balanced":Pipeline([("preprocess",make_preprocessor()),("model",LogisticRegression(C=1.,class_weight="balanced",max_iter=2000,random_state=42))])}
    predictions=dev[["release","SEQN","elevated_hba1c","validation_fold"]].copy()
    coefficients=[]; fold_rows=[]
    for name, model in models.items():
        score=np.full(len(dev),np.nan)
        for fold in range(config["development_folds"]):
            valid=dev.validation_fold.eq(fold).to_numpy(); train=~valid
            fitted=clone(model).fit(x.loc[train],y[train])
            score[valid]=fitted.predict_proba(x.loc[valid])[:,1]
            fold_rows.append({"model":name,"fold":fold,**metrics(y[valid],score[valid],.5)})
            if name!="dummy":
                names=fitted.named_steps["preprocess"].get_feature_names_out()
                for feature,coef in zip(names,fitted.named_steps["model"].coef_[0]):
                    coefficients.append({"model":name,"fold":fold,"encoded_feature":feature,"coefficient":float(coef)})
        predictions[name]=score
    predictions["reduced_cdc_inspired"]=reduced_score(x)
    for fold in range(5):
        v=dev.validation_fold.eq(fold)
        fold_rows.append({"model":"reduced_cdc_inspired","fold":fold,
            **metrics(y[v],predictions.loc[v,"reduced_cdc_inspired"],5,False)})
    result=[]; thresholds={}; reliability=[]; subgroup=[]; weighted=[]
    analysis=dev[["release","SEQN"]].merge(audit[["release","SEQN","analysis_weight"]],on=["release","SEQN"],validate="one_to_one")
    for name in FEATURES:
        score=predictions[name].to_numpy(); prob=name!="reduced_cdc_inspired"
        cutoff=choose_threshold(y,score,config["threshold_rule"]["minimum_validation_recall"])
        thresholds[name]=cutoff
        for mode,t in [("oof_selected",cutoff),("fixed_0.5" if prob else "partial_score_5_exploratory",.5 if prob else 5)]:
            result.append({"model":name,"threshold_mode":mode,"threshold":t,**metrics(y,score,t,prob)})
        for release in dev.release.unique():
            v=dev.release.eq(release).to_numpy()
            weighted.append({"model":name,"release":release,**metrics(y[v],score[v],cutoff,prob,analysis.loc[v,"analysis_weight"])})
        groups={"release":dev.release,"sex":dev.sex_nhanes.astype(str),
            "age":pd.cut(dev.age_topcoded,[19,39,59,100],labels=["20-39","40-59","60+"]),
            "bmi":pd.cut(dev.bmi,[0,25,30,np.inf],right=False,labels=["below25","25to30","30+"])}
        for kind,values in groups.items():
            for value in values.unique():
                v=(values==value).to_numpy(); positives=int(y[v].sum()); negatives=int(v.sum()-positives)
                subgroup.append({"model":name,"group":kind,"value":str(value),"n":int(v.sum()),"positive":positives,
                    "sparse":int(v.sum())<100 or min(positives,negatives)<20,**metrics(y[v],score[v],cutoff,prob)})
        if prob:
            bins=np.minimum((score*10).astype(int),9)
            for b in range(10):
                v=bins==b
                if v.any(): reliability.append({"model":name,"bin":b,"count":int(v.sum()),"mean_prediction":float(score[v].mean()),"observed_fraction":float(y[v].mean())})
    # Paired, release/label-stratified conditional intervals, thresholds fixed.
    rng=np.random.default_rng(config["random_seed"])
    strata=dev.groupby(["release","elevated_hba1c"]).indices.values()
    estimates={name:[] for name in FEATURES}
    for _ in range(bootstrap):
        idx=np.concatenate([rng.choice(s,len(s),replace=True) for s in strata])
        for name in FEATURES:
            score=predictions[name].to_numpy()[idx]
            m=metrics(y[idx],score,thresholds[name],name!="reduced_cdc_inspired")
            estimates[name].append([m[k] for k in ["average_precision","roc_auc","recall","specificity"]])
    intervals=[]
    for name,values in estimates.items():
        if values:
            bounds=np.quantile(values,[.025,.975],axis=0)
            for j,metric in enumerate(["average_precision","roc_auc","recall","specificity"]):
                intervals.append({"model":name,"metric":metric,"lower":bounds[0,j],"upper":bounds[1,j]})
    tables={"oof_predictions.csv":predictions,"metrics.csv":pd.DataFrame(result),"fold_metrics.csv":pd.DataFrame(fold_rows),
        "coefficients.csv":pd.DataFrame(coefficients),"reliability.csv":pd.DataFrame(reliability),
        "weighted_by_release.csv":pd.DataFrame(weighted),"subgroups.csv":pd.DataFrame(subgroup),"intervals.csv":pd.DataFrame(intervals)}
    for name,table in tables.items(): table.to_csv(out/name,index=False)
    manifest={"feature_usage":FEATURES,"bootstrap_replicates":bootstrap,"thresholds":thresholds,
        "config_sha256":digest(CONFIG_PATH),"code_sha256":digest(Path(__file__)),
        "split_sha256":digest(ROOT/"data/processed/m1/stage3/split_assignments.csv"),
        "warning":"Development estimates; threshold-selected metrics reuse OOF labels and are optimistic. Reduced score is NOT CDC.",
        "outputs":{n:digest(out/n) for n in tables}}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(pd.DataFrame(result).to_string(index=False))
    return out

if __name__=="__main__": run()
