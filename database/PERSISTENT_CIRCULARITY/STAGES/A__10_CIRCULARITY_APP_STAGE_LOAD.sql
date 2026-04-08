USE ROLE {{ sch_role_persistent_circularity }};

REMOVE @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE/STREAMLIT_APP_FILES;

PUT file://streamlit/*.*            @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE/STREAMLIT_APP_FILES             overwrite=true auto_compress=false;
PUT file://streamlit/components/*   @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE/STREAMLIT_APP_FILES/COMPONENTS  overwrite=true auto_compress=false;
PUT file://streamlit/tabs/*         @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE/STREAMLIT_APP_FILES/TABS        overwrite=true auto_compress=false;
PUT file://streamlit/services/*     @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE/STREAMLIT_APP_FILES/SERVICES    overwrite=true auto_compress=false;

LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_APP_STAGE;
