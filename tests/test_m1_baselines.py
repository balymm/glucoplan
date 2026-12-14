import numpy as np
import pandas as pd
import pytest
from src.glucoplan.screening.baselines import choose_threshold, metrics, reduced_score, FEATURES

def test_threshold_meets_recall_and_prefers_specificity():
    y=np.array([1,1,1,1,1,0,0,0]); score=np.array([.9,.8,.7,.6,.1,.5,.4,.2])
    cutoff=choose_threshold(y,score)
    assert cutoff==.6
    assert metrics(y,score,cutoff)['recall']==.8
    assert metrics(y,score,cutoff)['specificity']==1

def test_tied_scores_use_greater_equal():
    assert choose_threshold([1,1,0,0],[.5,.5,.5,.1])==.5
    assert metrics([1,1,0,0],[.5,.5,.5,.1],.5)['tp']==2

@pytest.mark.parametrize('scores',[[np.nan,.5],[1.1,.5],[-.1,.5]])
def test_invalid_probabilities_rejected(scores):
    with pytest.raises(ValueError): metrics([0,1],scores,.5)

def test_reduced_score_boundaries_and_feature_exclusion():
    x=pd.DataFrame({'age_topcoded':[39,40,50,60], 'sex_nhanes':[2,1,2,1], 'bmi':[24.9,25,30,40]})
    np.testing.assert_array_equal(reduced_score(x),[0,3,4,7])
    assert 'waist_cm' not in FEATURES['reduced_cdc_inspired']
    assert FEATURES['dummy']==[]

def test_score_is_not_treated_as_probability():
    result=metrics([0,0,1,1],[0,2,5,7],5,probability=False)
    assert result['recall']==1 and result['specificity']==1
    assert np.isnan(result['brier'])

def test_one_class_auc_is_explicitly_undefined():
    assert np.isnan(metrics([1,1],[.5,.8],.5)['roc_auc'])
